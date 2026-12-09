"""Turrican II: rumbles at hits, at the player's death, at power lines, at the super weapon, at
mines, and while the intro's laser cuts out Rainbow Arts' logo."""

from typing import NamedTuple

from fsuae_plugin.emulation.v1 import Frame, Memory

from .effects import Rumbler
from .signatures import matches_signature

# Turrican II's state:
# $EA: set while the player is a spinning star: the gyroscope, or the super weapon.
STAR = 0xEA
# $15A: set while the energy bar fills, at the start of a life.
# $15B: the energy, $37 when full; a hit takes 1 or 2 a frame while the player touches an enemy.
# $15C, $15D: the lives, two decimal digits; 0 until a game starts, then 3. A life is taken after
#   the death animation, more than a second after the energy runs out.
STATE = 0x15A
ENERGY_FULL = 0x37
# $1C1: 1 while the super weapon is available (once a life), 0 once it is used.
SUPER_WEAPON_AVAILABLE = 0x1C1
# $22F: set to 20 when a mine explodes, then counted down a frame at a time (a screen shake,
#   probably).
SHAKE = 0x22F
# $391C: the mines on the ground (a word, at most 10); one less when a mine explodes, 75 frames
#   after it is placed, or leaves the screen.
MINES = 0x391C
# $786C, $786D: the power lines left, two decimal digits; 3 at the start of a life.
POWER_LINES = 0x786C
# The game's extra life code, there while the game runs, so that the plugin does nothing in other
# software: lea $15C.w,a4; addq.b #1,1(a4).
SIGNATURE_ADDRESS = 0x74C0
SIGNATURE = bytes.fromhex("49f8 015c 522c 0001")

# Higher priorities are not cut short by lower ones.
HIT = 1
SHAKE_PRIORITY = 2
POWER_LINE = 2
SUPER_WEAPON = 2
DEATH = 3
# A hit's pulse is sent again while the energy keeps going down.
HIT_FRAMES = 6
# A power line takes 30 frames to cross the screen.
POWER_LINE_FRAMES = 30
# The super weapon lasts 300 frames; its bursts stop when it ends.
SUPER_WEAPON_FRAMES = 300
SUPER_WEAPON_BURSTS = (25, 12)
DEATH_FRAMES = 75


class State(NamedTuple):
    star: bool
    shake: int
    mines: int
    filling: bool
    energy: int
    lives: int
    super_weapon_available: bool
    power_lines: int


class Turrican2:
    def __init__(self, *, memory: Memory, rumbler: Rumbler) -> None:
        self.memory = memory
        self.rumbler = rumbler
        self.running = False
        self.reset()

    def reset(self) -> None:
        self.state: State | None = None
        # Whether the death rumble has played for this life.
        self.dead = False
        self.hit_until = 0
        self.super_weapon = False

    def on_frame_end(self, frame: Frame) -> None:
        running = matches_signature(self.memory, SIGNATURE_ADDRESS, SIGNATURE)
        if running != self.running:
            self.running = running
            print(f"Rumble: Turrican II {'found' if running else 'gone'} (frame {frame.number})")
            if not running:
                self.reset()
        if not running:
            return
        if frame.restored:
            # What happened before the restore is history: the restored state is the new baseline.
            self.reset()
        state = self.read()
        if state is None:
            # Not the game's state yet (while the game loads).
            self.reset()
            return
        if not frame.restored and self.state is not None:
            self.events(frame, self.state, state)
        self.state = state

    def read(self) -> State | None:
        memory = self.memory
        filling, energy, lives_tens, lives_ones = memory.read(STATE, 4)
        power_tens, power_ones = memory.read(POWER_LINES, 2)
        if max(lives_tens, lives_ones, power_tens, power_ones) > 9 or energy > ENERGY_FULL:
            return None
        return State(
            star=memory.read_u8(STAR) != 0,
            shake=memory.read_u8(SHAKE),
            mines=memory.read_u16(MINES),
            filling=filling != 0,
            energy=energy,
            lives=10 * lives_tens + lives_ones,
            super_weapon_available=memory.read_u8(SUPER_WEAPON_AVAILABLE) != 0,
            power_lines=10 * power_tens + power_ones,
        )

    def events(self, frame: Frame, old: State, new: State) -> None:
        if new.filling:
            self.dead = False
        elif new.energy < old.energy:
            if new.energy == 0:
                self.death(frame, "energy")
            elif frame.number >= self.hit_until - 2:
                if frame.number >= self.hit_until:
                    print(
                        f"Rumble: hit, energy {old.energy} -> {new.energy} (frame {frame.number})"
                    )
                strength = 0.35 if old.energy - new.energy == 1 else 0.55
                self.rumbler.play(frame, strength, strength, HIT_FRAMES, priority=HIT)
                self.hit_until = frame.number + HIT_FRAMES
        if new.lives == old.lives - 1:
            print(f"Rumble: lives {old.lives} -> {new.lives} (frame {frame.number})")
            if not self.dead:
                # A death without the energy running out first: the time, or a fall.
                self.death(frame, "lives")
            self.dead = False
        if new.power_lines == old.power_lines - 1:
            print(f"Rumble: power line, {new.power_lines} left (frame {frame.number})")
            self.rumbler.play(frame, 0.9, 0.6, POWER_LINE_FRAMES, fade=True, priority=POWER_LINE)
        if old.super_weapon_available and not new.super_weapon_available and new.lives == old.lives:
            print(f"Rumble: super weapon (frame {frame.number})")
            self.super_weapon = True
            self.rumbler.play(
                frame,
                0.8,
                0.8,
                SUPER_WEAPON_FRAMES,
                bursts=SUPER_WEAPON_BURSTS,
                priority=SUPER_WEAPON,
            )
        elif self.super_weapon and old.star and not new.star:
            print(f"Rumble: super weapon over (frame {frame.number})")
            self.super_weapon = False
            if self.rumbler.priority == SUPER_WEAPON:
                self.rumbler.stop()
        if new.shake > old.shake:
            # A mine that leaves the screen is not an explosion: no shake.
            what = "mine" if new.mines < old.mines else "screen shake"
            print(f"Rumble: {what}, {new.shake} frames (frame {frame.number})")
            self.rumbler.play(frame, 1.0, 0.6, new.shake, fade=True, priority=SHAKE_PRIORITY)

    def death(self, frame: Frame, reason: str) -> None:
        print(f"Rumble: death ({reason}, frame {frame.number})")
        self.dead = True
        self.super_weapon = False
        self.rumbler.play(frame, 1.0, 1.0, DEATH_FRAMES, priority=DEATH)


# The intro: a laser cuts out Rainbow Arts' logo, for about 200 frames.
# The intro's code, there while it runs: lea $30D1A(pc),a5; tst.w 8(a5), the laser's step, run
# while 8(a5) is 0.
INTRO_SIGNATURE_ADDRESS = 0x3025E
INTRO_SIGNATURE = bytes.fromhex("4bfa 0aba 4a6d 0008")
# $30D1E, $30D20: the cutting point (x, y), along the frame round the logo; $30D22: set when the
# laser has finished.
LASER = 0x30D1E
LASER_PRIORITY = 1
# Soft, more on the high frequency motor (low, high).
LASER_STRENGTH = (0.12, 0.25)
# The laser's rumble is sent again while the point keeps moving.
LASER_FRAMES = 6
LASER_STILL_FRAMES = 4


class Turrican2Intro:
    def __init__(self, *, memory: Memory, rumbler: Rumbler) -> None:
        self.memory = memory
        self.rumbler = rumbler
        self.point: bytes | None = None
        # The frame the point last moved in, or None before it has.
        self.moved: int | None = None
        self.cutting = False
        self.until = 0

    def forget(self) -> None:
        """Forgets the laser's history, out of the intro or after a restore (the restored point is
        the new baseline, and the rumble ended with the restore)."""
        self.point = None
        self.moved = None
        self.until = 0

    def on_frame_end(self, frame: Frame) -> None:
        if not matches_signature(self.memory, INTRO_SIGNATURE_ADDRESS, INTRO_SIGNATURE):
            self.forget()
            self.cutting = False
            return
        laser = self.memory.read(LASER, 6)
        point, finished = laser[:4], laser[4:] != b"\0\0"
        if frame.restored:
            self.forget()
        elif self.point is not None and point != self.point:
            self.moved = frame.number
        self.point = point
        # The point stands still for a frame now and then.
        cutting = (
            not finished
            and self.moved is not None
            and frame.number - self.moved <= LASER_STILL_FRAMES
        )
        if cutting != self.cutting:
            self.cutting = cutting
            print(
                f"Rumble: Turrican II's intro laser {'on' if cutting else 'off'} "
                f"(frame {frame.number})"
            )
        if cutting and frame.number >= self.until - 2:
            self.rumbler.play(frame, *LASER_STRENGTH, LASER_FRAMES, priority=LASER_PRIORITY)
            self.until = frame.number + LASER_FRAMES
