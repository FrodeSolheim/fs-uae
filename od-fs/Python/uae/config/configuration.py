"""A configuration: a base model and the settings made explicit on top of it.

Explicit settings are UAE options (in order; a key may repeat, as filesystem2 does) and FS-UAE
settings with no UAE equivalent (such as joystick_port_0_mode). Everything else is implicit and
follows the base model: changing the model keeps the explicit settings and moves the implicit ones
to the new model's values.

Every change is an edit, applied as a whole, with one notification after it to the subscribers
whose key sets it touches. An edit applied while a notification is delivered (by a listener) is
notified after it, so that subscribers hear the changes in order.

A started configuration is live while its launch runs: the launch's LiveState is attached to it.
While it is live, the live state checks every edit (only edits its live operations support are
available), turns each supported edit into a request to the session, and writes the values its
session's events decide (livestate.py). While a launch of it is prepared, it refuses every edit
(set_refusal).

The two namespaces never mix: an operation says whether it acts on a UAE option or an FS-UAE
setting, so a UAE option whdload is not the FS-UAE setting whdload.
"""

import logging
from collections import Counter, deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

from uae.config.basemodels import (
    DEFAULT_MODEL_ID,
    BaseModel,
    Option,
    base_models,
    get_base_model,
)

if TYPE_CHECKING:
    from uae.config.livestate import LiveState

logger = logging.getLogger(__name__)

LIVE_REASON = "Not available while the configuration is running"


# FS-UAE settings with no UAE equivalent, and their defaults, which depend on the base model.
# joystick_port_<n> is the host device connected to the port: a device's name, or "none"; ""
# (implicit, never saved) lets FS-UAE choose one. hard_drive_0 is a WHDLoad archive (more kinds of
# hard drives to come), mounted as DH0 when the configuration starts; whdload_args (the slave and
# WHDLoad's arguments, as FS-UAE Launcher's) boots it into its WHDLoad game, with whdload_version's
# WHDLoad ("" for the default). shared_volume = 1 mounts the data folder's Shared folder as the
# volume Shared: when the configuration starts, after its other hard drives (uae/config/volumes.py).
def port_device_key(port: int) -> str:
    """The FS-UAE setting of the host device connected to a joystick port."""
    return f"joystick_port_{port}"


def port_mode_key(port: int) -> str:
    """The FS-UAE setting of what is connected to a joystick port (joystick, mouse, CD32 gamepad,
    nothing)."""
    return f"joystick_port_{port}_mode"


FS_SETTING_KEYS = (
    port_device_key(0),
    port_mode_key(0),
    port_device_key(1),
    port_mode_key(1),
    "hard_drive_0",
    "whdload_args",
    "whdload_version",
    "shared_volume",
)

PORT_DEVICE_KEYS = (port_device_key(0), port_device_key(1))


def is_auto_device(value: str) -> bool:
    """Whether a port device's value lets FS-UAE choose the device: "" or "auto" (any case), as
    FS-UAE 3's files have it."""
    return value.lower() in ("", "auto")


def default_fs_setting(model: BaseModel, key: str) -> str:
    """The FS-UAE setting's value when it is implicit. Port 1 has the model's controller (a CD32
    gamepad on a CD32, as in FS-UAE 3), so implicit port modes follow the base model."""
    if key in PORT_DEVICE_KEYS:
        return ""
    if key == port_mode_key(0):
        return "mouse"
    if key == port_mode_key(1):
        return "cd32 gamepad" if model.id == "CD32" else "joystick"
    if key in ("hard_drive_0", "whdload_args", "whdload_version", "shared_volume"):
        return ""
    raise KeyError(key)


@dataclass(frozen=True)
class Set:
    """Replaces a UAE option's explicit lines with one, at the first one's place, or at the end."""

    key: str
    value: str


@dataclass(frozen=True)
class Append:
    """Adds a UAE option's line at the end, also for a key that is explicit already."""

    key: str
    value: str


@dataclass(frozen=True)
class Revert:
    """Makes a UAE option implicit."""

    key: str


@dataclass(frozen=True)
class SetSetting:
    """Sets an FS-UAE setting (a key in FS_SETTING_KEYS)."""

    key: str
    value: str


@dataclass(frozen=True)
class RevertSetting:
    """Makes an FS-UAE setting implicit."""

    key: str


@dataclass(frozen=True)
class Replace:
    """The whole configuration: the base model, the explicit UAE options in order and the FS-UAE
    settings."""

    base_model: str
    options: tuple[Option, ...] = ()
    fs_settings: tuple[tuple[str, str], ...] = ()


Op = Set | Append | Revert | SetSetting | RevertSetting | Replace

# A UAE option's explicit lines: each value with the number of the configuration's other explicit
# lines before it. Empty: the option is implicit. An FS-UAE setting's are its value, if explicit,
# as one line (its place means nothing).
KeyLines = tuple[tuple[int, str], ...]


@dataclass(frozen=True)
class SettingKey:
    """An FS-UAE setting's key where keys of both namespaces meet (the live state's), so that a UAE
    option is never taken for an FS-UAE setting of the same name."""

    key: str


# A UAE option's key (a string) or an FS-UAE setting's.
StoreKey = str | SettingKey


@dataclass(frozen=True)
class Edit:
    """Operations applied in order, as one change; a new base model is applied before them."""

    ops: tuple[Op, ...] = ()
    base_model: str | None = None

    @classmethod
    def of(cls, *ops: Op, base_model: str | None = None) -> "Edit":
        return cls(ops, base_model)

    @classmethod
    def combine(cls, *edits: "Edit") -> "Edit":
        models = {e.base_model for e in edits if e.base_model is not None}
        if len(models) > 1:
            raise ValueError(f"Edits with different base models: {sorted(models)}")
        return cls(tuple(op for e in edits for op in e.ops), next(iter(models), None))


class EditUnavailable(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class ConfigChange:
    """What an edit changed: the UAE options and FS-UAE settings whose value or explicitness
    changed, everything (a new base model, Replace), and whether what is saved changed."""

    options: frozenset[str] = frozenset()
    settings: frozenset[str] = frozenset()
    everything: bool = False
    saved: bool = False


@dataclass(frozen=True)
class KeySet:
    """UAE options by key or prefix (a prefix matches the key itself and <prefix>_<rest>), FS-UAE
    settings by key, or everything (ALL, which also hears changes of order only)."""

    options: frozenset[str] = frozenset()
    option_prefixes: frozenset[str] = frozenset()
    settings: frozenset[str] = frozenset()
    everything: bool = False

    ALL: ClassVar["KeySet"]

    @classmethod
    def of(
        cls,
        options: Iterable[str] = (),
        option_prefixes: Iterable[str] = (),
        settings: Iterable[str] = (),
    ) -> "KeySet":
        return cls(frozenset(options), frozenset(option_prefixes), frozenset(settings))

    def union(self, other: "KeySet") -> "KeySet":
        return KeySet(
            self.options | other.options,
            self.option_prefixes | other.option_prefixes,
            self.settings | other.settings,
            self.everything or other.everything,
        )

    def matches_option(self, key: str) -> bool:
        if self.everything or key in self.options:
            return True
        return any(key == p or key.startswith(p + "_") for p in self.option_prefixes)

    def matches(self, change: ConfigChange) -> bool:
        if self.everything or change.everything:
            return True
        if not self.settings.isdisjoint(change.settings):
            return True
        return any(self.matches_option(key) for key in change.options)


KeySet.ALL = KeySet(everything=True)

Listener = Callable[[ConfigChange], None]


class Subscription:
    def __init__(self, keys: KeySet, listener: Listener, owner: "Subscribers") -> None:
        self.keys = keys
        self.listener: Listener | None = listener
        self._owner = owner

    @property
    def closed(self) -> bool:
        return self.listener is None

    def close(self) -> None:
        """Ends the subscription; its listener is never called again."""
        if self.listener is not None:
            self.listener = None
            self._owner._subscriptions.remove(self)


class Subscribers:
    """Subscriptions by key set, and the delivery of changes to them: a change notified while one
    is delivered (by a listener) is delivered after it, so that subscribers hear them in order."""

    def __init__(self) -> None:
        self._subscriptions: list[Subscription] = []
        # Notifications waiting for the one being delivered.
        self._pending: deque[ConfigChange] = deque()
        self._delivering = False

    def subscribe(self, keys: KeySet, listener: Listener) -> Subscription:
        subscription = Subscription(keys, listener, self)
        self._subscriptions.append(subscription)
        return subscription

    def notify(self, change: ConfigChange) -> None:
        """Delivers the change to every subscriber whose keys it touches, after the notifications
        already being delivered. A listener that fails is logged, and the others still hear it."""
        self._pending.append(change)
        if self._delivering:
            return
        self._delivering = True
        try:
            while self._pending:
                change = self._pending.popleft()
                for subscription in list(self._subscriptions):
                    listener = subscription.listener
                    if listener is None or not subscription.keys.matches(change):
                        continue
                    try:
                        listener(change)
                    except Exception:
                        logger.exception("Error in configuration listener %r", listener)
        finally:
            self._delivering = False
            self._pending.clear()


def _set(explicit: list[Option], key: str, value: str) -> None:
    for i, (k, _) in enumerate(explicit):
        if k == key:
            explicit[i] = (key, value)
            explicit[i + 1 :] = [o for o in explicit[i + 1 :] if o[0] != key]
            return
    explicit.append((key, value))


def _fs_setting_key(key: str) -> str:
    if key not in FS_SETTING_KEYS:
        raise KeyError(key)
    return key


def op_key(op: Op) -> StoreKey | None:
    """The UAE option or FS-UAE setting the operation names (None: Replace names every key)."""
    if isinstance(op, Set | Append | Revert):
        return op.key
    if isinstance(op, SetSetting | RevertSetting):
        return SettingKey(op.key)
    return None


def _op_keys(edit: Edit) -> list[StoreKey]:
    """The UAE options and FS-UAE settings the edit's operations name, in order."""
    return [key for key in map(op_key, edit.ops) if key is not None]


def _changes(change: "ConfigChange", key: StoreKey) -> bool:
    if isinstance(key, SettingKey):
        return key.key in change.settings
    return key in change.options


def _values_by_key(options: Iterable[Option]) -> dict[str, list[str]]:
    values: dict[str, list[str]] = {}
    for key, value in options:
        values.setdefault(key, []).append(value)
    return values


class Configuration:
    def __init__(self, base_model_id: str = DEFAULT_MODEL_ID) -> None:
        self._base_model = get_base_model(base_model_id)
        self._explicit: list[Option] = []
        self._fs_settings: dict[str, str] = {}
        self._subscribers = Subscribers()
        self._revision = 0
        self._live: "LiveState | None" = None
        # Why every edit is refused now (set_refusal), or None.
        self._refusal: str | None = None

    # Edits and notifications

    @property
    def revision(self) -> int:
        """Changes when what Save writes changes, and only then."""
        return self._revision

    def check(self, edit: Edit) -> str | None:
        """Why the edit is unavailable, or None."""
        if self._refusal is not None:
            return self._refusal
        if self._live is not None:
            return self._live.check(edit)
        return None

    def set_refusal(self, reason: str | None) -> None:
        """While reason is set, every edit is refused with it (a launch of the configuration being
        prepared); None allows them again. Notifies every key, so that what shows them checks
        again."""
        if reason == self._refusal:
            return
        self._refusal = reason
        self._notify(ConfigChange(everything=True))

    def apply(self, edit: Edit) -> None:
        """Applies the whole edit or nothing (EditUnavailable, or the error of an operation that
        fails), then notifies once, if anything changed (later, if a notification is being
        delivered). On a live configuration, the edit becomes one request to the session."""
        reason = self.check(edit)
        if reason is not None:
            raise EditUnavailable(reason)
        model, explicit, fs_settings, everything = self._edited(edit)
        saved = (model.id, explicit, fs_settings) != (
            self._base_model.id,
            self._explicit,
            self._fs_settings,
        )
        if not saved:
            return
        before = _values_by_key(self._explicit)
        after = _values_by_key(explicit)
        change = ConfigChange(
            options=frozenset(
                k for k in before.keys() | after.keys() if before.get(k) != after.get(k)
            ),
            settings=frozenset(
                k
                for k in self._fs_settings.keys() | fs_settings.keys()
                if self._fs_settings.get(k) != fs_settings.get(k)
            ),
            everything=everything or model.id != self._base_model.id,
            saved=True,
        )
        live = self._live
        # The keys the edit changes, in the order they first appear in it.
        requested = [k for k in dict.fromkeys(_op_keys(edit)) if _changes(change, k)]
        if live is not None:
            live.prepare_request(requested)
        self._base_model = model
        self._explicit = explicit
        self._fs_settings = fs_settings
        self._revision += 1
        if live is not None:
            live.send_request(requested)
        self._notify(change)

    def preview(self, edit: Edit) -> "Configuration":
        """A copy with the edit applied (not live, unchecked), to see what the edit would make."""
        model, explicit, fs_settings, _ = self._edited(edit)
        other = Configuration(model.id)
        other._explicit = explicit
        other._fs_settings = fs_settings
        return other

    def _edited(self, edit: Edit) -> tuple[BaseModel, list[Option], dict[str, str], bool]:
        """The base model, explicit options and FS-UAE settings after the edit, and whether it
        replaces everything."""
        model = self._base_model
        explicit = list(self._explicit)
        fs_settings = dict(self._fs_settings)
        everything = False
        if edit.base_model is not None:
            model = get_base_model(edit.base_model)
        for op in edit.ops:
            match op:
                case Set(key, value):
                    _set(explicit, key, value)
                case Append(key, value):
                    explicit.append((key, value))
                case Revert(key):
                    explicit = [o for o in explicit if o[0] != key]
                case SetSetting(key, value):
                    fs_settings[_fs_setting_key(key)] = value
                case RevertSetting(key):
                    fs_settings.pop(_fs_setting_key(key), None)
                case Replace(model_id, options, settings):
                    model = get_base_model(model_id)
                    explicit = list(options)
                    fs_settings = {_fs_setting_key(k): v for k, v in settings}
                    everything = True
        return model, explicit, fs_settings, everything

    def _notify(self, change: ConfigChange) -> None:
        self._subscribers.notify(change)

    def subscribe(self, keys: KeySet, listener: Listener) -> Subscription:
        """Calls listener after each edit that changes a key in keys (KeySet.ALL: any edit)."""
        return self._subscribers.subscribe(keys, listener)

    # The live state

    @property
    def live(self) -> "LiveState | None":
        """The live state of the launch running this configuration, or None."""
        return self._live

    def attach(self, live: "LiveState") -> None:
        """Makes the configuration live; notifies every key, and changes nothing that is saved."""
        if self._live is not None:
            raise ValueError(f"The configuration is live already (launch {self._live.launch})")
        self._live = live
        live.attach(self)
        self._notify(ConfigChange(everything=True))

    def detach(self) -> None:
        """Ends the configuration's live state, if it has one; notifies every key. The values stay
        as they are, requested choices included."""
        if self._live is None:
            return
        self._live.end()
        self._live = None
        self._notify(ConfigChange(everything=True))

    def key_lines(self, key: StoreKey) -> KeyLines:
        """The UAE option's explicit lines, each with its place among the other explicit lines (an
        FS-UAE setting's: its value as one line, if explicit)."""
        if isinstance(key, SettingKey):
            value = self._fs_settings.get(key.key)
            return () if value is None else ((0, value),)
        lines: list[tuple[int, str]] = []
        others = 0
        for k, v in self._explicit:
            if k == key:
                lines.append((others, v))
            else:
                others += 1
        return tuple(lines)

    def lines_value(self, key: StoreKey, lines: KeyLines) -> str:
        """The value the key would have with these explicit lines (its last line's, or the base
        model's), "" for none."""
        if lines:
            return lines[-1][1]
        if isinstance(key, SettingKey):
            return default_fs_setting(self._base_model, key.key)
        return self._base_model.values.get(key) or ""

    def value(self, key: StoreKey) -> str:
        """The UAE option's value (as get, "" for none) or the FS-UAE setting's."""
        if isinstance(key, SettingKey):
            return self.get_fs_setting(key.key)
        return self.get(key) or ""

    def write_live_lines(
        self,
        lines: Mapping[StoreKey, KeyLines],
        status_changed: Iterable[StoreKey] = (),
        everything: bool = False,
    ) -> None:
        """For the live state, which decides a live configuration's requested keys: puts each key's
        explicit lines back as given, at their places, unchecked, and notifies once of the keys
        written and of those whose live status changed (everything: of every key). The revision
        changes when what Save writes did."""
        written = {key for key, key_lines in lines.items() if self._put_key_lines(key, key_lines)}
        if written:
            self._revision += 1
        keys = written.union(status_changed)
        if keys or everything:
            self._notify(
                ConfigChange(
                    options=frozenset(k for k in keys if isinstance(k, str)),
                    settings=frozenset(k.key for k in keys if isinstance(k, SettingKey)),
                    everything=everything,
                    saved=bool(written),
                )
            )

    def _put_key_lines(self, key: StoreKey, lines: KeyLines) -> bool:
        """Puts the key's explicit lines back as given, at their places; returns whether anything
        changed."""
        if isinstance(key, SettingKey):
            before = self._fs_settings.get(key.key)
            if lines:
                self._fs_settings[key.key] = lines[-1][1]
            else:
                self._fs_settings.pop(key.key, None)
            return self._fs_settings.get(key.key) != before
        others = [o for o in self._explicit if o[0] != key]
        explicit: list[Option] = []
        for i in range(len(others) + 1):
            explicit.extend((key, v) for place, v in lines if min(place, len(others)) == i)
            if i < len(others):
                explicit.append(others[i])
        if explicit == self._explicit:
            return False
        self._explicit = explicit
        return True

    # The base model

    @property
    def base_model(self) -> BaseModel:
        return self._base_model

    def set_base_model(self, model_id: str) -> None:
        self.apply(Edit(base_model=model_id))

    # Explicit UAE options

    @property
    def explicit_options(self) -> list[Option]:
        return list(self._explicit)

    def is_explicit(self, key: str) -> bool:
        return any(k == key for k, _ in self._explicit)

    def explicit_keys(self, prefix: str) -> list[str]:
        """The explicit UAE options that are prefix or start with <prefix>_, in order, once each."""
        keys = [k for k, _ in self._explicit if k == prefix or k.startswith(prefix + "_")]
        return list(dict.fromkeys(keys))

    def base_value(self, key: str) -> str | None:
        """The base model's value, also where an explicit option masks it, or None."""
        return self._base_model.values.get(key)

    def set(self, key: str, value: str) -> None:
        self.apply(Edit.of(Set(key, value)))

    def append(self, key: str, value: str) -> None:
        self.apply(Edit.of(Append(key, value)))

    def revert(self, keys: Iterable[str]) -> None:
        """Makes these keys implicit again."""
        self.apply(Edit(tuple(Revert(k) for k in keys)))

    # FS-UAE settings

    @property
    def explicit_fs_settings(self) -> dict[str, str]:
        return dict(self._fs_settings)

    def get_fs_setting(self, key: str) -> str:
        if key in self._fs_settings:
            return self._fs_settings[key]
        return default_fs_setting(self._base_model, key)

    def is_fs_setting_explicit(self, key: str) -> bool:
        return key in self._fs_settings

    def set_fs_setting(self, key: str, value: str) -> None:
        self.apply(Edit.of(SetSetting(key, value)))

    def revert_fs_setting(self, key: str) -> None:
        self.apply(Edit.of(RevertSetting(key)))

    # Expanded options

    def expand(self) -> list[Option]:
        """The full UAE options: the base model's, with the explicit options on top. An explicit
        key that occurs once replaces the base model's value in place; a repeated explicit key
        replaces all of the base model's lines of that key. Keys not in the base model, and repeated
        keys, follow in the order they were made explicit."""
        counts = Counter(k for k, _ in self._explicit)
        single = {k: v for k, v in self._explicit if counts[k] == 1}
        table_keys = {k for k, _ in self._base_model.options}
        options: list[Option] = []
        for key, value in self._base_model.options:
            if key in single:
                options.append((key, single[key]))
            elif counts[key] == 0:
                options.append((key, value))
        options.extend(o for o in self._explicit if counts[o[0]] > 1 or o[0] not in table_keys)
        return options

    def get(self, key: str) -> str | None:
        """The value of key in the expanded options, or None. A repeated key's value is its last
        line's, as UAE reads it (the last one wins)."""
        for k, v in reversed(self._explicit):
            if k == key:
                return v
        return self._base_model.values.get(key)

    # Copies and loading

    def copy(self) -> "Configuration":
        other = Configuration(self._base_model.id)
        other._explicit = list(self._explicit)
        other._fs_settings = dict(self._fs_settings)
        return other

    @classmethod
    def from_options(
        cls, options: Iterable[Option], base_model_id: str | None = None
    ) -> "Configuration":
        """A configuration whose expanded options are these, with the base model given, or else the
        one that leaves the fewest explicit options. Options the base model has but these lack stay
        implicit (with the base model's value)."""
        options = list(options)
        if base_model_id is not None:
            return cls._from_options(options, get_base_model(base_model_id))
        candidates = [cls._from_options(options, model) for model in base_models()]
        return min(candidates, key=lambda c: len(c._explicit))

    @classmethod
    def _from_options(cls, options: list[Option], model: BaseModel) -> "Configuration":
        config = cls(model.id)
        counts = Counter(k for k, _ in options)
        values = model.values
        config._explicit = [
            (k, v) for k, v in options if counts[k] > 1 or k not in values or values[k] != v
        ]
        return config
