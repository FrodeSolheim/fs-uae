"""The alpha pill: a hint pill (fsuae/gui/hintpill.py) just below the main window's title bar,
its tail pointing up at the title bar's ALPHA pill, that says that this is an alpha build. Builds
whose prerelease stage (fsuae.prerelease, FSUAE_PRERELEASE in configure.ac) is "alpha", the stage
the ALPHA pill shows, get it. Its close button hides it for the rest of the stage: it saves the
stage as the setting DISMISSED_KEY, and a build of that stage shows no pill (the ALPHA pill still
says it); a later stage's pill would show again.

It is a top-level in the chrome band, like the title bar, in front of it and of every window, so
that its tail reaches over the title bar's background; the tail takes no presses, so a press there
reaches the title bar. It is shown while the drop panel is (the workspace is, and no session runs),
so never over the Amiga's picture, and only while there is an ALPHA pill to point at: FS-UAE's own
title bar is shown, with the pill, and not in fullscreen. It is placed so that its tail is under
the ALPHA pill's centre, as far as the client area allows.

Its text: "Alpha build." in bold, then the rest, plain (no action), cut short with an ellipsis
when the client area is too narrow for it, the whole text then kept for a tooltip."""

from collections.abc import Callable

from fsapp.api.surface._handover import CHROME_BAND, set_band
from fsgui.signal import Signal
from fsuae.gui.hintpill import HintPill
from fsuae.gui.tail import TILE_GAP, TailDirection
from fsuae.services.settingsservice import SettingsService

# The stage the pill is shown for, and the setting that holds the stage whose pill was closed.
STAGE = "alpha"
DISMISSED_KEY = "prerelease_banner_dismissed"

TITLE = "Alpha build."
TEXT = (
    " The user interface isn't finished, and many features are missing or incomplete. Expect"
    " changes and rough edges."
)

# The space between the ALPHA pill's bottom edge and the pill's top edge, in design units.
GAP = TILE_GAP + 3

# The ALPHA pill's rectangle in the client area's design units (x, y, width, height).
Rect = tuple[float, float, float, float]


class AlphaPill(HintPill):
    def __init__(
        self,
        shown: Callable[[], bool],
        settings: SettingsService,
        target: Callable[[], Rect | None],
    ) -> None:
        super().__init__("Alpha build", "alpha-pill", self.dismiss, tail=TailDirection.UP)
        set_band(self.get_surface(), CHROME_BAND)
        self._shown = shown
        self._settings = settings
        self._target = target
        self.set_text(TITLE, TEXT)
        # For screen readers, as a note read once when it is shown (fsgui has no accessibility
        # yet).
        self.accessible_role = "note"
        self.accessible_name = TITLE + TEXT

    def describe_text(self) -> str:
        return self.accessible_name

    def is_dismissed(self) -> bool:
        return self._settings.get(DISMISSED_KEY) == STAGE

    def dismiss(self) -> None:
        """Hides the pill, for the rest of the stage."""
        self._settings.set(DISMISSED_KEY, STAGE)
        self.follow()

    def follow(self) -> None:
        """Shown while shown() is true and there is an ALPHA pill, unless dismissed, with its tail
        at the ALPHA pill."""
        target = self._target()
        visible = target is not None and self._shown() and not self.is_dismissed()
        if target is not None:
            x, y, width, height = target
            self.place(x + width / 2, y + height, GAP)
        if visible != self.visible:
            self.set_visible(visible)
            if visible:
                self.raise_()


def setup_alpha_pill(
    prerelease: str,
    shown: Callable[[], bool],
    shown_changed: Signal[[]],
    settings: SettingsService,
    target: Callable[[], Rect | None],
    target_changed: Signal[[]],
) -> AlphaPill | None:
    """Puts the alpha pill on the workspace if the prerelease stage is STAGE and its pill was not
    closed (settings), shown while shown() is true and target() gives the ALPHA pill's rectangle,
    following both when shown_changed or target_changed is emitted (or follow is called); None
    otherwise."""
    if prerelease != STAGE or settings.get(DISMISSED_KEY) == STAGE:
        return None
    pill = AlphaPill(shown, settings, target)
    pill.on(shown_changed, pill.follow)
    pill.on(target_changed, pill.follow)
    pill.follow()
    return pill
