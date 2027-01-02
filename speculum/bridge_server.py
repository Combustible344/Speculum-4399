"""Local TCP bridge that feeds Xbox controller state to the injected SWF layer.

Flash Player standalone has no Gamepad API (see
https://stackoverflow.com/questions/6802341/does-the-flash-incubator-support-joystick-gamepad-input),
so the injected ActionScript cannot read a pad by itself.  Instead we poll
XInput here and stream a compact binary frame over loopback; the SWF turns the
received buttons into synthetic ``KeyboardEvent``s on the game stage.

Protocol
--------
Client -> server: nothing (a single byte is tolerated and ignored).
Server -> client: a continuous stream of 14-byte frames::

    0x47 | seq u8 | buttons u16le | lx i16le | ly i16le | rx i16le | ry i16le | lt u8 | rt u8

The leading ``0x47`` ('G') magic lets the Flash side resynchronise if a read
ever splits a frame.  A "no controller connected" frame is still sent (all
zeroes) so the SWF can show an accurate status line instead of hanging on
"connecting".
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from pathlib import Path

from .xinput import XInput

LOG = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_POLL_HZ = 120

# Sent as the first bytes on a connection; Flash Player answers a policy request
# on a socket with "<policy-file-request/>\0" and some builds insist on a reply
# before allowing the connection.  Sending it unconditionally is harmless
# because the client parser skips anything that is not a 0x47 frame header.
_POLICY = (
    b'<?xml version="1.0"?><cross-domain-policy>'
    b'<allow-access-from domain="*" to-ports="*"/></cross-domain-policy>\x00'
)
_POLICY_REQUEST = b"<policy-file-request/>\x00"


class GamepadBridge:
    """Owns the listening socket, the XInput poller and one SWF client."""

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = 0,
        poll_hz: int = DEFAULT_POLL_HZ,
        index: int | None = None,
        send_policy: bool = False,
        port_file: Path | None = None,
    ) -> None:
        self._host = host
        self._poll_hz = max(10, min(poll_hz, 240))
        self._index = index
        self._send_policy = send_policy
        self._port_file = port_file
        self._server: socket.socket | None = None
        self._client: socket.socket | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

        if port:
            self.bind(port)

    # -- lifecycle ----------------------------------------------------------

    def bind(self, port: int = 0) -> int:
        """Bind the listener now so the port is known before the SWF loads."""
        if self._server is not None:
            return self.port
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((self._host, port))
        server.listen(4)
        server.settimeout(0.5)
        self._server = server
        LOG.info("gamepad bridge listening on %s:%d", self._host, self.port)
        self._publish_port()
        return self.port

    def _publish_port(self, path: Path | None = None) -> None:
        """Write the live port to a stable file the SWF can re-read.

        Main.swf starts looking for the bridge as soon as the game is loaded,
        which can be before out/gamepad.json has been rewritten with the live
        port (the OS picks it, so it changes every run). This file is written the
        moment the listener exists and never contains a stale value, so the
        injected layer can recover instead of latching onto last run's port.
        """
        target = path or self._port_file
        if target is None:
            return
        try:
            target.write_text(str(self.port), encoding="utf-8")
        except OSError as exc:
            LOG.warning("could not publish the gamepad port to %s: %s", target, exc)

    @property
    def port(self) -> int:
        if self._server is None:
            return 0
        return int(self._server.getsockname()[1])

    @property
    def host(self) -> str:
        return self._host

    def start(self) -> None:
        """Spawn the accept loop (daemon thread, safe to call twice)."""
        if self._thread is not None and self._thread.is_alive():
            return
        self.bind()
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._serve, name="gamepad-bridge", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._drop_client()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        if self._server is not None:
            try:
                self._server.close()
            except OSError:
                pass
            self._server = None

    def __enter__(self) -> "GamepadBridge":
        self.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.stop()

    # -- internals ----------------------------------------------------------

    def _drop_client(self) -> None:
        with self._lock:
            client, self._client = self._client, None
        if client is not None:
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                client.close()
            except OSError:
                pass

    def _serve(self) -> None:
        assert self._server is not None
        while not self._stop.is_set():
            try:
                conn, addr = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            LOG.info("SWF connected from %s:%s", addr[0], addr[1])
            try:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            conn.settimeout(0.5)
            # Loopback needs no cross-domain policy, and sending one would put
            # junk in front of the frame stream; only do it on request.
            if self._send_policy:
                try:
                    conn.sendall(_POLICY)
                except OSError:
                    conn.close()
                    continue

            self._drop_client()
            with self._lock:
                self._client = conn
            try:
                self._pump(conn)
            finally:
                LOG.info("SWF disconnected")
                self._drop_client()
        LOG.debug("bridge accept loop exited")

    def _pump(self, conn: socket.socket) -> None:
        api = XInput()
        if not api.load():
            LOG.error("XInput unavailable - is this Windows with a controller driver?")
        interval = 1.0 / self._poll_hz
        seq = 0
        reported_waiting = False
        reported_connected = False
        last_error: float = 0.0
        discovered: int | None = self._index

        while not self._stop.is_set():
            started = time.perf_counter()

            # Drain whatever the SWF sent; it should send nothing, but a policy
            # request must not fill the receive buffer.
            try:
                data = conn.recv(256)
                if not data:
                    return
                if _POLICY_REQUEST in data:
                    conn.sendall(_POLICY)
            except socket.timeout:
                pass
            except OSError:
                return
            state = None
            if discovered is not None:
                state = api.read(discovered)
                if state is None:
                    # The user may have unplugged it; rescan from scratch.
                    discovered = None

            if state is None:
                sample = api.first_connected()
                if sample is not None and len(sample.slots) > 0:
                    discovered = sample.slots[0]
                    state = sample

            if state is None:
                if not reported_waiting:
                    LOG.warning("no controller detected - plug one in anytime")
                    reported_waiting = True
                frame = bytes(14)  # zeroes, magic byte 0x00 => SWF keeps status
            else:
                if not reported_connected:
                    LOG.info("controller on slot %s: %s", discovered, state.buttons)
                    reported_connected = True
                frame = state.to_bytes(seq)

            try:
                conn.sendall(frame)
            except OSError as exc:
                now = time.monotonic()
                if now - last_error > 5:
                    LOG.warning("send failed (%s); waiting for the SWF to reconnect", exc)
                    last_error = now
                return

            seq = (seq + 1) & 0xFF
            elapsed = time.perf_counter() - started
            if elapsed < interval:
                time.sleep(interval - elapsed)


def start_bridge(port: int = 0, poll_hz: int = DEFAULT_POLL_HZ) -> GamepadBridge:
    """Convenience helper used by ``main.py run``."""
    bridge = GamepadBridge(port=port, poll_hz=poll_hz)
    bridge.start()
    return bridge
