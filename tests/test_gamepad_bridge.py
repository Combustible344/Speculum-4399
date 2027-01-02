"""Protocol tests for the gamepad bridge: no gamepad hardware required.

Covers the two places where a silent failure would be hard to debug later:

* the byte layout of the frames the Python side sends, and
* the stream resynchronisation logic mirrored from GamepadInput.as, including
  the "frame split across two reads" case that a TCP socket produces happily.

Run:  py -3 -m tests.test_gamepad_bridge
"""

from __future__ import annotations

import socket
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from speculum import bridge_server, xinput  # noqa: E402
from speculum.xinput import (  # noqa: E402
    PAD_A,
    PAD_LEFT,
    PAD_LB,
    PAD_UP,
    PadState,
)

FRAME_SIZE = 14
MAGIC = 0x47


# --------------------------------------------------------------------------
# 1. byte layout
# --------------------------------------------------------------------------


def test_frame_layout() -> None:
    state = PadState(
        connected=True, buttons=PAD_A | PAD_LB, lx=-1234, ly=2345, rx=-1, ry=1, lt=7, rt=9
    )
    frame = state.to_bytes(0xAB)
    assert len(frame) == FRAME_SIZE, f"expected {FRAME_SIZE} bytes, got {len(frame)}"
    magic, seq, buttons, lx, ly, rx, ry, lt, rt = struct.unpack("<BBHhhhhBB", frame)
    assert magic == MAGIC
    assert seq == 0xAB
    assert buttons == PAD_A | PAD_LB
    assert (lx, ly, rx, ry) == (-1234, 2345, -1, 1)
    assert (lt, rt) == (7, 9)
    print("ok  frame layout is 14 bytes and matches the AS3 reader")


# --------------------------------------------------------------------------
# 2. stream parser, mirrored from GamepadInput.as
# --------------------------------------------------------------------------


class As3Reader:
    """Port of speculum/gamepad/GamepadInput.as#feed, byte for byte."""

    def __init__(self) -> None:
        self.pending = bytearray()
        self.frames: list[tuple[int, int, int, int, int, int, int, int]] = []
        self.resyncs = 0

    def feed(self, chunk: bytes) -> int:
        self.pending.extend(chunk)
        consumed = 0
        while len(self.pending) >= FRAME_SIZE:
            if self.pending[0] != MAGIC:
                # AS3: find the next header candidate, but always keep the last
                # FRAME_SIZE - 1 bytes so a freshly received partial frame is
                # not thrown away (that is what made the buffer grow forever).
                try:
                    nxt = self.pending.index(MAGIC, 1)
                except ValueError:
                    nxt = -1
                if nxt < 0:
                    self.pending = self.pending[-(FRAME_SIZE - 1) :]
                    break
                self.resyncs += nxt
                self.pending = self.pending[nxt:]
                continue
            (
                _magic,
                seq,
                buttons,
                lx,
                ly,
                rx,
                ry,
                lt,
                rt,
            ) = struct.unpack("<BBHhhhhBB", bytes(self.pending[:FRAME_SIZE]))
            self.frames.append((seq, buttons, lx, ly, rx, ry, lt, rt))
            self.pending = self.pending[FRAME_SIZE:]
            consumed += 1
        return consumed


def test_parser_whole_frames() -> None:
    reader = As3Reader()
    stream = b"".join(
        PadState(connected=True, buttons=i, lx=i * 10, ly=-i, rx=0, ry=0, lt=0, rt=0).to_bytes(i)
        for i in range(5)
    )
    assert reader.feed(stream) == 5
    assert [f[1] for f in reader.frames] == [0, 1, 2, 3, 4]
    assert reader.pending == b"", "no bytes should be left over"
    print("ok  5 whole frames parse into 5 samples")


def test_parser_split_frames() -> None:
    """The case that actually happens: a 14-byte frame split across reads."""
    reader = As3Reader()
    stream = b"".join(
        PadState(connected=True, buttons=i, lx=0, ly=0, rx=0, ry=0, lt=0, rt=0).to_bytes(i)
        for i in range(4)
    )
    # 1 byte at a time is the worst case a socket can hand us.
    for index in range(len(stream)):
        reader.feed(stream[index : index + 1])
    assert len(reader.frames) == 4, f"lost frames: got {len(reader.frames)}"
    assert [f[1] for f in reader.frames] == [0, 1, 2, 3]
    print("ok  byte-by-byte delivery still yields all 4 frames (pending buffer works)")

    # and a large chunk containing many frames at once
    reader2 = As3Reader()
    assert reader2.feed(stream * 10) == 40
    print("ok  a 560-byte chunk yields 40 frames")


def test_parser_resync() -> None:
    """Garbage or a policy reply must not wedge the reader forever."""
    reader = As3Reader()
    junk = b'<?xml version="1.0"?><cross-domain-policy/>\x00'
    good = PadState(connected=True, buttons=PAD_UP, lx=0, ly=0, rx=0, ry=0, lt=0, rt=0).to_bytes(3)
    reader.feed(junk + good)
    assert len(reader.frames) == 1, f"expected 1 good frame, got {len(reader.frames)}"
    assert reader.frames[0][1] == PAD_UP
    assert reader.resyncs == len(junk), f"should skip exactly the junk: {reader.resyncs}"
    print(f"ok  resynchronised past {reader.resyncs} junk bytes and kept the good frame")


def test_parser_handles_prolonged_idle() -> None:
    """Regression: idle frames contain no magic byte, so the no-magic path runs
    on every read. The buffer must stay bounded at FRAME_SIZE - 1 bytes instead
    of accumulating until the reader is useless."""
    reader = As3Reader()
    for _ in range(200):
        reader.feed(bytes(FRAME_SIZE))  # 200 idle frames
    assert reader.frames == []
    assert len(reader.pending) == FRAME_SIZE - 1, (
        f"pending grew to {len(reader.pending)} bytes over 200 idle frames"
    )
    # ... and a real frame arriving right after the idle period still parses.
    good = PadState(connected=True, buttons=PAD_A, lx=0, ly=0, rx=0, ry=0, lt=0, rt=0).to_bytes(1)
    reader.feed(good)
    assert len(reader.frames) == 1, f"lost the frame after idle: {reader.frames}"
    assert reader.frames[0][1] == PAD_A
    print("ok  prolonged idle keeps pending at 13 bytes and still parses the next frame")


def test_parser_rejects_short_tail() -> None:
    reader = As3Reader()
    reader.feed(PadState(connected=True, buttons=1, lx=0, ly=0, rx=0, ry=0, lt=0, rt=0).to_bytes(0)[:9])
    assert reader.frames == [], "a partial frame must not be parsed"
    assert len(reader.pending) == 9, "the partial frame must be retained"
    print("ok  a 9-byte partial frame is retained, not misparsed")


# --------------------------------------------------------------------------
# 3. end to end: bridge -> socket -> parser
# --------------------------------------------------------------------------


class FakeXInput:
    """Stands in for speculum.xinput.XInput so the test needs no hardware."""

    def __init__(self, api) -> None:
        self._api = api

    def load(self) -> bool:
        return True

    def read(self, index: int = 0):
        return self._api.read(index)

    def first_connected(self):
        return self._api.read(0)


class CyclingApi:
    """Reports a controller that walks left, then presses A."""

    def __init__(self) -> None:
        self.calls = 0

    def read(self, index: int = 0):
        if index != 0:
            return None
        self.calls += 1
        buttons = PAD_LEFT if self.calls < 8 else (PAD_LEFT | PAD_A)
        return PadState(
            connected=True,
            packet=self.calls,
            buttons=buttons,
            lx=-20000,
            ly=0,
            rx=0,
            ry=0,
            lt=0,
            rt=0,
        )


def test_end_to_end() -> None:
    """Bridge -> TCP -> parser, with only the lowest XInput call faked.

    Patching XInput.read (rather than swapping out the whole XInput class) keeps
    the real first_connected() slot discovery in the path. A hand written fake
    that skipped it made the bridge report "no controller" and stream nothing but
    idle frames - which is exactly the failure this test exists to catch.
    """
    fake = CyclingApi()
    original_read = xinput.XInput.read
    xinput.XInput.read = lambda self, index=0: fake.read(index)  # type: ignore[method-assign]
    bridge = bridge_server.GamepadBridge(poll_hz=240)
    try:
        bridge.start()
        client = socket.create_connection((bridge.host, bridge.port), timeout=3)
        client.settimeout(3)
        reader = As3Reader()
        received = b""
        while len(received) < FRAME_SIZE * 20:
            chunk = client.recv(4096)
            if not chunk:
                break
            received += chunk
            reader.feed(chunk)

        assert reader.resyncs == 0, "the parser should never have to resync on a clean stream"
        assert len(reader.frames) >= 20, f"only got {len(reader.frames)} frames"
        seqs = [f[0] for f in reader.frames[:20]]
        assert seqs == list(range(20)), f"sequence numbers not monotonic: {seqs}"

        buttons = [f[1] for f in reader.frames]
        assert buttons[0] & PAD_LEFT, f"first frame should hold left, got {buttons[0]:#x}"
        assert not (buttons[0] & PAD_A), "A must not be set in the first frame"
        assert buttons[-1] & PAD_A, "A should be pressed by the end of the run"
        assert fake.calls >= 20, f"poller only ran {fake.calls} times"
        print(
            f"ok  end to end: {len(reader.frames)} frames, seq monotonic, "
            f"left+A tracked, poller ran {fake.calls}x"
        )
        client.close()
    finally:
        bridge.stop()
        xinput.XInput.read = original_read  # type: ignore[method-assign]


def test_idle_stream_when_no_pad() -> None:
    """With no controller the bridge must still emit well formed idle frames."""
    original_read = xinput.XInput.read
    xinput.XInput.read = lambda self, index=0: None  # type: ignore[method-assign]
    bridge = bridge_server.GamepadBridge(poll_hz=240)
    try:
        bridge.start()
        client = socket.create_connection((bridge.host, bridge.port), timeout=3)
        client.settimeout(3)
        reader = As3Reader()
        received = b""
        while len(received) < FRAME_SIZE * 5:
            chunk = client.recv(4096)
            if not chunk:
                break
            received += chunk
            reader.feed(chunk)

        # Idle frames are all zeroes, so the AS3 reader finds no magic byte. It
        # must hold a bounded tail instead of inventing button data or growing.
        assert reader.frames == [], f"idle frames parsed as {len(reader.frames)} button samples"
        assert len(received) >= FRAME_SIZE * 5, f"only received {len(received)} bytes"
        assert len(reader.pending) == FRAME_SIZE - 1, (
            f"pending should settle at {FRAME_SIZE - 1} bytes, got {len(reader.pending)}"
        )
        print(f"ok  no-pad stream: {len(received)} idle bytes swallowed, pending bounded at 13")
        client.close()
    finally:
        bridge.stop()
        xinput.XInput.read = original_read  # type: ignore[method-assign]


def test_pad_appears_after_idle() -> None:
    """The realistic case: the game is already running when the pad is plugged in."""
    original_read = xinput.XInput.read
    state = {"connected": False, "calls": 0}

    def read(self, index: int = 0):
        if index != 0 or not state["connected"]:
            return None
        state["calls"] += 1
        return PadState(
            connected=True,
            packet=state["calls"],
            buttons=PAD_A,
            lx=0,
            ly=0,
            rx=0,
            ry=0,
            lt=0,
            rt=0,
        )

    xinput.XInput.read = read  # type: ignore[method-assign]
    bridge = bridge_server.GamepadBridge(poll_hz=240)
    try:
        bridge.start()
        client = socket.create_connection((bridge.host, bridge.port), timeout=3)
        client.settimeout(3)
        reader = As3Reader()

        # Phase 1: idle frames while nothing is plugged in.
        idle = b""
        while len(idle) < FRAME_SIZE * 10:
            chunk = client.recv(4096)
            if not chunk:
                break
            idle += chunk
            reader.feed(chunk)
        assert reader.frames == [], "idle phase should produce no samples"

        # Phase 2: the user plugs the pad in; real frames must start parsing.
        state["connected"] = True
        live = b""
        while len(reader.frames) < 5:
            chunk = client.recv(4096)
            if not chunk:
                break
            live += chunk
            reader.feed(chunk)

        assert len(reader.frames) >= 5, f"only parsed {len(reader.frames)} frames after hotplug"
        assert all(f[1] == PAD_A for f in reader.frames[:5]), "A should be held on every frame"
        print(f"ok  hotplug during idle: {len(idle)} idle bytes then {len(reader.frames)} live frames")
        client.close()
    finally:
        bridge.stop()
        xinput.XInput.read = original_read  # type: ignore[method-assign]


def main() -> int:
    tests = [
        test_frame_layout,
        test_parser_whole_frames,
        test_parser_split_frames,
        test_parser_resync,
        test_parser_handles_prolonged_idle,
        test_parser_rejects_short_tail,
        test_end_to_end,
        test_idle_stream_when_no_pad,
        test_pad_appears_after_idle,
    ]
    for test in tests:
        try:
            test()
        except AssertionError as exc:
            print(f"FAIL {test.__name__}: {exc}")
            return 1
    print(f"\nall {len(tests)} gamepad bridge tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
