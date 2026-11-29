"""A view of the configuration it follows (or of none): its values with their live status and
rejection reasons, edits checked and applied through the configuration's own check (while live, an
edit becomes one request to the session), and notifications of its changes and of the keys a report
of its launch changes (what the session has decides which edits the store takes). Following another
configuration notifies every key. The configuration window's rows each see their configuration
through a view (fsuae/configrows.py)."""

import logging

from uae.config.configuration import (
    ConfigChange,
    Configuration,
    Edit,
    EditUnavailable,
    KeySet,
    Listener,
    StoreKey,
    Subscribers,
    Subscription,
)
from uae.config.livestate import LiveState, LiveStatus

logger = logging.getLogger(__name__)

NO_LAUNCH_REASON = "Not available until a configuration is running"

EVERYTHING = ConfigChange(everything=True)


class ConfigurationView:
    def __init__(self, no_configuration_reason: str = NO_LAUNCH_REASON) -> None:
        self._config: Configuration | None = None
        self._subscription: Subscription | None = None
        self._live: LiveState | None = None
        self._live_subscription: Subscription | None = None
        self._no_configuration_reason = no_configuration_reason
        self._subscribers = Subscribers()

    def follow(self, config: Configuration | None) -> None:
        """Follows the configuration (None: none); notifies every key."""
        if self._subscription is not None:
            self._subscription.close()
            self._subscription = None
        self._config = config
        if config is not None:
            self._subscription = config.subscribe(KeySet.ALL, self._config_changed)
        self._follow_live()
        self._subscribers.notify(EVERYTHING)

    def _config_changed(self, change: ConfigChange) -> None:
        if change.everything:
            # Attached or detached.
            self._follow_live()
        self._subscribers.notify(change)

    def _config_live(self) -> LiveState | None:
        return self._config.live if self._config is not None else None

    def _follow_live(self) -> None:
        live = self._config_live()
        if live is self._live:
            return
        if self._live_subscription is not None:
            self._live_subscription.close()
            self._live_subscription = None
        self._live = live
        if live is not None:
            self._live_subscription = live.subscribe(KeySet.ALL, self._subscribers.notify)

    @property
    def config(self) -> Configuration | None:
        return self._config

    def get(self, key: str) -> str:
        """The UAE option's value in the store, "" for none."""
        if self._config is None:
            return ""
        return self._config.get(key) or ""

    def status(self, key: StoreKey) -> LiveStatus:
        """The key's live status: requested while the session has not done its newest request;
        applied otherwise (also when the configuration is not live)."""
        live = self._config_live()
        return live.status(key) if live is not None else "applied"

    def rejection_reason(self, key: StoreKey) -> str:
        """The key's last rejection reason while live, or ""."""
        live = self._config_live()
        return live.rejection_reason(key) if live is not None else ""

    def check(self, edit: Edit) -> str | None:
        """Why the configuration refuses the edit, or None."""
        if self._config is None:
            return self._no_configuration_reason
        return self._config.check(edit)

    def reason(self) -> str | None:
        """Why the configuration refuses every edit now (no configuration, or a launch with no
        report yet), or None."""
        return self.check(Edit())

    def apply(self, edit: Edit) -> str | None:
        """Applies the edit to the configuration; a refused one changes nothing, and its reason is
        returned (and logged)."""
        if self._config is None:
            reason = self._no_configuration_reason
        else:
            try:
                self._config.apply(edit)
                return None
            except EditUnavailable as e:
                reason = e.reason
        logger.info("Edit %r refused: %s", edit, reason)
        return reason

    def subscribe(self, keys: KeySet, listener: Listener) -> Subscription:
        """Calls listener after each change of a key in keys (also of its live status)."""
        return self._subscribers.subscribe(keys, listener)
