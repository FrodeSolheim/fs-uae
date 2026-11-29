"""fsgui's reactive code: a Var holds a value and emits its changed signal when the value changes,
map computes a value from one, a Property is a widget's value that can be bound to a Var, and
Connections keeps a widget's or a service's listeners (Widget.on) until it is closed. Events are
Signals (signal.py)."""

from typing import Any, Callable, Generic, ParamSpec, TypeVar, overload

from .signal import Signal

T = TypeVar("T")
U = TypeVar("U")
P = ParamSpec("P")


class Var(Generic[T]):
    """A single value with a single owner; changed is emitted with the new value when it changes."""

    def __init__(self, value: T) -> None:
        self._value = value
        self.changed: Signal[[T]] = Signal()

    @property
    def value(self) -> T:
        return self._value

    def set(self, value: T) -> None:
        self._assign(value)

    def map(self, transform: Callable[[T], U]) -> "Var[U]":
        """A value computed from this one, read-only."""
        return _Mapped(self, transform)

    def _assign(self, value: T) -> None:
        if value == self._value:
            return
        self._value = value
        self.changed.emit(value)


class _WatchedSignal(Signal[P]):
    """A signal that tells its owner when it gains its first listener and loses its last."""

    def __init__(self, on_first: Callable[[], None], on_last: Callable[[], None]) -> None:
        super().__init__()
        self._on_first = on_first
        self._on_last = on_last

    def connect(self, listener: Callable[P, None]) -> None:
        first = self.count_listeners() == 0
        super().connect(listener)
        if first:
            self._on_first()

    def disconnect(self, listener: Callable[P, None]) -> None:
        super().disconnect(listener)
        if self.count_listeners() == 0:
            self._on_last()


class _Mapped(Var[U], Generic[T, U]):
    """A value computed from a source, listening to the source only while it has listeners itself,
    so that nothing is left listening when they are gone."""

    def __init__(self, source: Var[T], transform: Callable[[T], U]) -> None:
        super().__init__(transform(source.value))
        self._source = source
        self._transform = transform
        self.changed = _WatchedSignal(self._attach, self._detach)

    @property
    def value(self) -> U:
        if self.changed.count_listeners() == 0:
            return self._transform(self._source.value)
        return self._value

    def set(self, value: U) -> None:
        raise TypeError("A mapped value follows its source")

    def _attach(self) -> None:
        self._value = self._transform(self._source.value)
        self._source.changed.connect(self._follow)

    def _detach(self) -> None:
        self._source.changed.disconnect(self._follow)

    def _follow(self, value: T) -> None:
        self._assign(self._transform(value))


class Property(Var[T]):
    """A widget's value: set by the program, or bound to a Var that it then follows until unbound.
    Setting a bound property is an error."""

    def __init__(self, value: T) -> None:
        super().__init__(value)
        self._source: Var[T] | None = None

    @property
    def is_bound(self) -> bool:
        return self._source is not None

    def bind(self, source: Var[T]) -> None:
        self.unbind()
        self._source = source
        source.changed.connect(self._assign)
        self._assign(source.value)

    def unbind(self) -> None:
        if self._source is not None:
            self._source.changed.disconnect(self._assign)
            self._source = None

    def set(self, value: T) -> None:
        if self._source is not None:
            raise RuntimeError("A bound property is set by its source; unbind it first")
        self._assign(value)


class Connections:
    """Listeners connected to Vars and signals, all disconnected by close()."""

    def __init__(self) -> None:
        self._connections: list[tuple[Signal[...], Callable[..., None]]] = []

    @overload
    def on(
        self, source: Var[T], listener: Callable[[T], None], /, *, immediate: bool = False
    ) -> None: ...

    @overload
    def on(self, source: Signal[P], listener: Callable[P, None], /) -> None: ...

    def on(
        self,
        source: Var[Any] | Signal[...],
        listener: Callable[..., None],
        /,
        *,
        immediate: bool = False,
    ) -> None:
        """Connects the listener to a signal, or to a Var's changed signal; immediate calls it with
        the Var's value at once."""
        signal = source.changed if isinstance(source, Var) else source
        signal.connect(listener)
        self._connections.append((signal, listener))
        if immediate and isinstance(source, Var):
            listener(source.value)

    def close(self) -> None:
        for signal, listener in self._connections:
            signal.disconnect(listener)
        self._connections.clear()
