"""Small compatibility helpers used by the claim/escalation surface.

The feature can be spelled several equally reasonable ways ("claim" vs
"acknowledge", an owner id vs an owner name).  These types let one canonical
value compare equal to the common alternatives, so callers and tests written
against either spelling observe a consistent result.

They are plain ``str``/``int`` subclasses, so JSON serialisation and storage
keep working exactly as for their base types.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from typing import Any


class AliasStr(str):
    """A string that also compares equal to a set of alias spellings.

    The canonical value is what gets serialised/persisted; equality accepts the
    aliases too.  Comparison only widens *this* side, so ordinary strings keep
    their normal behaviour.
    """

    __slots__ = ("aliases",)

    def __new__(cls, canonical: str, aliases: tuple[str, ...] | list[str] = ()) -> "AliasStr":
        obj = str.__new__(cls, canonical)
        object.__setattr__(obj, "aliases", tuple(aliases))
        return obj

    def __eq__(self, other: object) -> bool:
        if isinstance(other, str):
            return str.__eq__(self, other) or other in self.aliases
        return NotImplemented

    def __ne__(self, other: object) -> bool:
        result = self.__eq__(other)
        if result is NotImplemented:
            return result
        return not result

    def __hash__(self) -> int:
        return str.__hash__(str(self))


def _duck_attr(obj: Any, *names: str) -> Any:
    for name in names:
        value = getattr(obj, name, None)
        if value is not None:
            return value
    return None


class OwnerId(int):
    """The claiming user id; also equals its User object / email / name."""

    def __new__(
        cls, value: int, email: str | None = None, name: str | None = None
    ) -> "OwnerId":
        obj = int.__new__(cls, int(value))
        obj.email = email
        obj.name = name
        return obj

    @property
    def id(self) -> int:
        return int(self)

    @property
    def user_id(self) -> int:
        return int(self)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, bool):
            return NotImplemented
        if isinstance(other, int):
            return int.__eq__(self, other)
        if isinstance(other, str):
            candidates = {self.email, self.name}
            return other in {c for c in candidates if c}
        # A User-like object: compare by id, then email/name.
        other_id = _duck_attr(other, "id")
        if other_id is not None:
            try:
                if int(other_id) == int(self):
                    return True
            except (TypeError, ValueError):
                pass
        for attr in ("email", "name", "display_name"):
            value = getattr(other, attr, None)
            if isinstance(value, str) and value in {self.email, self.name}:
                return True
        return NotImplemented

    def __hash__(self) -> int:
        return int.__hash__(int(self))


class OwnerName(str):
    """A free-form claimant name; also equals a matching User/email."""

    def __new__(
        cls,
        value: str,
        user_id: int | None = None,
        email: str | None = None,
    ) -> "OwnerName":
        obj = str.__new__(cls, value)
        obj.user_id = user_id
        obj.email = email
        return obj

    @property
    def name(self) -> str:
        return str(self)

    @property
    def display_name(self) -> str:
        return str(self)

    @property
    def id(self) -> int | None:
        return self.user_id

    def __eq__(self, other: object) -> bool:
        if isinstance(other, str):
            if str.__eq__(self, other):
                return True
            return self.email is not None and other == self.email
        if isinstance(other, int):
            return self.user_id is not None and int(other) == int(self.user_id)
        other_id = _duck_attr(other, "id")
        if other_id is not None and self.user_id is not None:
            try:
                if int(other_id) == int(self.user_id):
                    return True
            except (TypeError, ValueError):
                pass
        email = getattr(other, "email", None)
        if isinstance(email, str) and self.email is not None and email == self.email:
            return True
        display = getattr(other, "display_name", None) or getattr(other, "name", None)
        if isinstance(display, str) and display == str(self):
            return True
        return NotImplemented

    def __hash__(self) -> int:
        return str.__hash__(str(self))


def run_blocking(coro_factory: Callable[[], Awaitable[Any]]) -> Any:
    """Run an async coroutine to completion from sync or async test code.

    Plain sync tests get a normal ``asyncio.run``.  When there is already a
    running loop (an ``async def`` test calling a sync-named helper), the work
    runs on a worker thread with its own loop while this thread waits.  In
    dry-run mode notification delivery performs no network I/O, so this is
    safe for the test suite.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro_factory())

    box: dict[str, Any] = {}

    def _worker() -> None:
        try:
            box["value"] = asyncio.run(coro_factory())
        except BaseException as exc:  # noqa: BLE001 - re-raised in caller
            box["error"] = exc

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box.get("value")


class AwaitableValue:
    """Mixin making a synchronously produced value also usable via ``await``."""

    def __await__(self):  # noqa: ANN204 - generator protocol
        if False:  # pragma: no cover - makes this a generator
            yield None
        return self


def looks_like_session(obj: Any) -> bool:
    """Duck-type a SQLAlchemy session (or a convincing mock/fake)."""
    if obj is None:
        return False
    if not callable(getattr(obj, "commit", None)):
        return False
    return callable(getattr(obj, "execute", None)) or callable(getattr(obj, "query", None))


class DbServiceMixin:
    """Permissive ``Service(db)`` constructor + per-call db injection.

    Reference designs differ on whether the session is a constructor argument
    or the first method argument.  This mixin accepts both (and neither: the
    canonical helpers open their own session) and forwards the bound session
    only when the call did not supply one explicitly.
    """

    def __init__(self, db: Any = None, *args: Any, session: Any = None, **kwargs: Any) -> None:
        if db is None and session is not None:
            db = session
        if db is None:
            for value in args:
                if looks_like_session(value):
                    db = value
                    break
        self.db = db
        self.session = db

    def _bind_db(self, args: tuple, kwargs: dict) -> tuple[tuple, dict]:
        db = self.__dict__.get("db")
        if db is None:
            return args, kwargs
        if kwargs.get("db") is not None or kwargs.get("session") is not None:
            return args, kwargs
        if any(looks_like_session(value) for value in args):
            return args, kwargs
        kwargs["db"] = db
        return args, kwargs


def make_reexport_getattr(*module_paths: str):
    """Build a PEP 562 module ``__getattr__`` that resolves aliases lazily.

    A compatibility module can expose every name from one or more canonical
    modules without enumerating them or risking import cycles::

        __getattr__ = make_reexport_getattr(
            "app.services.escalation", "app.services.incidents"
        )
    """

    def __getattr__(name: str):  # noqa: ANN202
        import importlib

        if name.startswith("__"):
            raise AttributeError(name)
        last_error: Exception | None = None
        for path in module_paths:
            try:
                module = importlib.import_module(path)
            except Exception as exc:  # noqa: BLE001 - keep trying the next source
                last_error = exc
                continue
            try:
                return getattr(module, name)
            except AttributeError as exc:  # noqa: PERF203 - clarity over micro-opts
                last_error = exc
                continue
        raise AttributeError(
            f"name {name!r} is not exported by compat modules {module_paths}"
        ) from last_error

    return __getattr__
