"""XInput polling without third-party dependencies.

Uses ctypes against ``XInput1_4.dll`` (Win8+) with a fallback to
``XInput9_1_0.dll`` (ships with every Windows since Vista).  The dll is loaded
lazily so that importing this module never fails on a machine without a pad.

Button bit layout (kept in sync with ``core/speculum/gamepad/GamepadInput.as``)::

    bit 0..3   dpad up/down/left/right
    bit 4..7   start/back/lthumb/rthumb
    bit 8..11  LB/RB/A/B
    bit 12..15 X/Y
"""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from dataclasses import dataclass, field

LOG = logging.getLogger(__name__)

# --- button bits (shared contract with GamepadInput.as) ----------------------
PAD_UP = 1 << 0
PAD_DOWN = 1 << 1
PAD_LEFT = 1 << 2
PAD_RIGHT = 1 << 3
PAD_START = 1 << 4
PAD_BACK = 1 << 5
PAD_LTHUMB = 1 << 6
PAD_RTHUMB = 1 << 7
PAD_LB = 1 << 8
PAD_RB = 1 << 9
PAD_A = 1 << 10
PAD_B = 1 << 11
PAD_X = 1 << 12
PAD_Y = 1 << 13

BUTTON_BITS = {
    "dpad_up": PAD_UP,
    "dpad_down": PAD_DOWN,
    "dpad_left": PAD_LEFT,
    "dpad_right": PAD_RIGHT,
    "start": PAD_START,
    "back": PAD_BACK,
    "lthumb": PAD_LTHUMB,
    "rthumb": PAD_RTHUMB,
    "lb": PAD_LB,
    "rb": PAD_RB,
    "a": PAD_A,
    "b": PAD_B,
    "x": PAD_X,
    "y": PAD_Y,
}

# XINPUT_GAMEPAD wButtons flags
_XINPUT_DPAD_UP = 0x0001
_XINPUT_DPAD_DOWN = 0x0002
_XINPUT_DPAD_LEFT = 0x0004
_XINPUT_DPAD_RIGHT = 0x0008
_XINPUT_START = 0x0010
_XINPUT_BACK = 0x0020
_XINPUT_LEFT_THUMB = 0x0040
_XINPUT_RIGHT_THUMB = 0x0080
_XINPUT_LEFT_SHOULDER = 0x0100
_XINPUT_RIGHT_SHOULDER = 0x0200
_XINPUT_A = 0x1000
_XINPUT_B = 0x2000
_XINPUT_X = 0x4000
_XINPUT_Y = 0x8000

_WBUTTON_MAP = (
    (_XINPUT_DPAD_UP, PAD_UP),
    (_XINPUT_DPAD_DOWN, PAD_DOWN),
    (_XINPUT_DPAD_LEFT, PAD_LEFT),
    (_XINPUT_DPAD_RIGHT, PAD_RIGHT),
    (_XINPUT_START, PAD_START),
    (_XINPUT_BACK, PAD_BACK),
    (_XINPUT_LEFT_THUMB, PAD_LTHUMB),
    (_XINPUT_RIGHT_THUMB, PAD_RTHUMB),
    (_XINPUT_LEFT_SHOULDER, PAD_LB),
    (_XINPUT_RIGHT_SHOULDER, PAD_RB),
    (_XINPUT_A, PAD_A),
    (_XINPUT_B, PAD_B),
    (_XINPUT_X, PAD_X),
    (_XINPUT_Y, PAD_Y),
)

MAX_CONTROLLERS = 4


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", wintypes.WORD),
        ("bLeftTrigger", ctypes.c_ubyte),
        ("bRightTrigger", ctypes.c_ubyte),
        ("sThumbLX", ctypes.c_short),
        ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short),
        ("sThumbRY", ctypes.c_short),
    ]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [
        ("dwPacketNumber", wintypes.DWORD),
        ("Gamepad", XINPUT_GAMEPAD),
    ]


@dataclass
class PadState:
    """One sample of a controller, already translated to the wire contract."""

    connected: bool = False
    packet: int = 0
    buttons: int = 0
    lx: int = 0
    ly: int = 0
    rx: int = 0
    ry: int = 0
    lt: int = 0
    rt: int = 0
    slots: tuple[int, ...] = field(default_factory=tuple)

    def to_bytes(self, seq: int) -> bytes:
        """Pack into the 14-byte wire frame consumed by GamepadInput.as."""
        return bytes(
            (
                0x47,  # 'G'
                seq & 0xFF,
                self.buttons & 0xFF,
                (self.buttons >> 8) & 0xFF,
                self.lx & 0xFF,
                (self.lx >> 8) & 0xFF,
                self.ly & 0xFF,
                (self.ly >> 8) & 0xFF,
                self.rx & 0xFF,
                (self.rx >> 8) & 0xFF,
                self.ry & 0xFF,
                (self.ry >> 8) & 0xFF,
                self.lt,
                self.rt,
            )
        )


class XInput:
    """Thin ctypes wrapper around the XInput entry points."""

    def __init__(self) -> None:
        self._lib = None
        self._get_state = None
        self._dll_name = None

    @property
    def available(self) -> bool:
        return self._get_state is not None

    @property
    def dll_name(self) -> str | None:
        return self._dll_name

    def load(self) -> bool:
        if self._get_state is not None:
            return True
        for name in ("XInput1_4.dll", "XInput1_3.dll", "XInput9_1_0.dll"):
            try:
                lib = ctypes.WinDLL(name)  # type: ignore[attr-defined]
                get_state = lib.XInputGetState
            except (OSError, AttributeError):
                continue
            get_state.restype = wintypes.DWORD
            get_state.argtypes = [wintypes.DWORD, ctypes.POINTER(XINPUT_STATE)]
            self._lib, self._get_state, self._dll_name = lib, get_state, name
            LOG.info("XInput backend: %s", name)
            return True
        LOG.warning("no XInput dll could be loaded; gamepad support disabled")
        return False

    def read(self, index: int = 0) -> PadState | None:
        """Return the state of ``index``, or None when the slot is empty."""
        if self._get_state is None and not self.load():
            return None
        state = XINPUT_STATE()
        if self._get_state(index, ctypes.byref(state)) != 0:  # ERROR_SUCCESS
            return None

        pad = state.Gamepad
        buttons = 0
        for flag, bit in _WBUTTON_MAP:
            if pad.wButtons & flag:
                buttons |= bit
        return PadState(
            connected=True,
            packet=int(state.dwPacketNumber),
            buttons=buttons,
            lx=int(pad.sThumbLX),
            ly=int(pad.sThumbLY),
            rx=int(pad.sThumbRX),
            ry=int(pad.sThumbRY),
            lt=int(pad.bLeftTrigger),
            rt=int(pad.bRightTrigger),
        )

    def first_connected(self) -> PadState | None:
        """Sample all four slots so we can report which ones are live."""
        found: PadState | None = None
        used: list[int] = []
        for slot in range(MAX_CONTROLLERS):
            state = self.read(slot)
            if state is None:
                continue
            used.append(slot)
            if found is None:
                state.slots = (slot,)
                found = state
        if found is not None:
            found.slots = tuple(used)
        return found


if __name__ == "__main__":
    # Manual smoke test: run `py -3 -m speculum.xinput` and press buttons.
    import time

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    api = XInput()
    if not api.load():
        raise SystemExit("XInput unavailable")
    print("polling slot 0 - press Ctrl+C to stop")
    try:
        while True:
            sample = api.read(0)
            if sample is None:
                print("no controller in slot 0")
            else:
                print(
                    f"packet={sample.packet:>10} buttons=0x{sample.buttons:04X} "
                    f"L=({sample.lx:>6},{sample.ly:>6}) R=({sample.rx:>6},{sample.ry:>6}) "
                    f"T=({sample.lt:>3},{sample.rt:>3})"
                )
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
