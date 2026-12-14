"""Transport abstractions (UDP, TCP-COBS, pyserial ST-LINK VCP) and fault injectors."""

from __future__ import annotations

import os
import random
import socket
import subprocess
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Self

from .icd_v4 import (
    HEARTBEAT_STRUCT,
    HELLO_REQ_STRUCT,
    MSG_HEARTBEAT,
    MSG_HELLO_REQ,
    MSG_HELLO_RSP,
    DecodedFrame,
    FrameDecodeError,
    HelloResponse,
    pack_cobs_frame,
    pack_udp_frame,
    parse_hello_rsp,
    unpack_cobs_frame,
    unpack_udp_frame,
)


class TransportTimeoutError(TimeoutError):
    """Raised when a transport exchange receives no valid response within timeout_s."""


class PILTransport(ABC):
    """Abstract bidirectional frame transport for ICD_V4."""

    @abstractmethod
    def connect(self) -> None:
        """Open underlying socket or serial stream."""

    @abstractmethod
    def exchange(
        self, msg_type: int, seq: int, payload: bytes, flags: int = 0
    ) -> tuple[DecodedFrame, float]:
        """Transmit one frame and wait for matching seq response, returning (frame, rtt_us)."""

    @abstractmethod
    def close(self) -> None:
        """Close underlying transport."""

    def send_hello(self, seq: int = 1, *, req_nonce: int = 0xCAFEBABE) -> HelloResponse:
        req = HELLO_REQ_STRUCT.pack(req_nonce, int(time.perf_counter() * 1e6), 0, 0, 0)
        fr, _ = self.exchange(MSG_HELLO_REQ, seq, req, flags=0)
        if fr.msg_type != MSG_HELLO_RSP:
            raise FrameDecodeError(f"Expected HELLO_RSP (0x81), got 0x{fr.msg_type:02X}")
        return parse_hello_rsp(fr.payload)

    def ping_heartbeat(self, seq: int) -> tuple[int, int, int, int, float]:
        t1 = int(time.perf_counter() * 1e6)
        pl = HEARTBEAT_STRUCT.pack(t1, 0, 0)
        fr, rtt_us = self.exchange(MSG_HEARTBEAT, seq, pl, flags=0)
        t4 = int(time.perf_counter() * 1e6)
        if fr.msg_type != MSG_HEARTBEAT or len(fr.payload) != HEARTBEAT_STRUCT.size:
            raise FrameDecodeError("Bad HEARTBEAT response")
        r_t1, r_t2, r_t3 = HEARTBEAT_STRUCT.unpack(fr.payload)
        return r_t1, r_t2, r_t3, t4, rtt_us


class UdpTransport(PILTransport):
    """ICD_V4 UDP transport (CRC-32 per datagram)."""

    def __init__(self, host: str, port: int, *, timeout_s: float = 0.5) -> None:
        self.addr = (host, int(port))
        self.timeout_s = float(timeout_s)
        self.sock: socket.socket | None = None

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(self.timeout_s)

    def exchange(
        self, msg_type: int, seq: int, payload: bytes, flags: int = 0
    ) -> tuple[DecodedFrame, float]:
        assert self.sock is not None
        pkt = pack_udp_frame(msg_type, seq, payload, flags=flags)
        t0 = time.perf_counter()
        self.sock.sendto(pkt, self.addr)
        deadline = t0 + self.timeout_s
        while True:
            rem = deadline - time.perf_counter()
            if rem <= 0.0:
                raise TransportTimeoutError(f"UDP timeout waiting for seq={seq}")
            self.sock.settimeout(rem)
            try:
                rx, _ = self.sock.recvfrom(4096)
            except TimeoutError as exc:
                raise TransportTimeoutError(f"UDP timeout waiting for seq={seq}") from exc
            try:
                fr = unpack_udp_frame(rx)
            except FrameDecodeError:
                continue
            if fr.seq == seq:
                return fr, (time.perf_counter() - t0) * 1e6

    def send_corrupted(self, msg_type: int, seq: int, payload: bytes, flags: int = 0) -> None:
        assert self.sock is not None
        pkt = bytearray(pack_udp_frame(msg_type, seq, payload, flags=flags))
        pkt[-1] ^= 0xFF
        self.sock.sendto(bytes(pkt), self.addr)

    def close(self) -> None:
        if self.sock is not None:
            self.sock.close()
            self.sock = None


class TcpCobsTransport(PILTransport):
    """Virtual-serial COBS + CRC-16/CCITT transport over loopback TCP (T1 framing parity)."""

    def __init__(self, host: str, port: int, *, timeout_s: float = 0.5) -> None:
        self.addr = (host, int(port))
        self.timeout_s = float(timeout_s)
        self.sock: socket.socket | None = None
        self._rx_buf = bytearray()

    def connect(self) -> None:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        s.settimeout(self.timeout_s)
        s.connect(self.addr)
        self.sock = s
        self._rx_buf.clear()

    def _read_one_frame(self, deadline: float) -> bytes:
        assert self.sock is not None
        while True:
            z_idx = self._rx_buf.find(b"\x00")
            if z_idx >= 0:
                frame = bytes(self._rx_buf[: z_idx + 1])
                del self._rx_buf[: z_idx + 1]
                return frame
            rem = deadline - time.perf_counter()
            if rem <= 0.0:
                raise TransportTimeoutError("TCP-COBS read timeout")
            self.sock.settimeout(rem)
            try:
                chunk = self.sock.recv(1024)
            except TimeoutError as exc:
                raise TransportTimeoutError("TCP-COBS socket timeout") from exc
            if not chunk:
                raise TransportTimeoutError("TCP-COBS connection closed by target")
            self._rx_buf.extend(chunk)

    def exchange(
        self, msg_type: int, seq: int, payload: bytes, flags: int = 0
    ) -> tuple[DecodedFrame, float]:
        assert self.sock is not None
        pkt = pack_cobs_frame(msg_type, seq, payload, flags=flags)
        t0 = time.perf_counter()
        self.sock.sendall(pkt)
        deadline = t0 + self.timeout_s
        while True:
            raw_cobs = self._read_one_frame(deadline)
            try:
                fr = unpack_cobs_frame(raw_cobs)
            except FrameDecodeError:
                continue
            if fr.seq == seq:
                return fr, (time.perf_counter() - t0) * 1e6

    def send_corrupted(self, msg_type: int, seq: int, payload: bytes, flags: int = 0) -> None:
        assert self.sock is not None
        pkt = bytearray(pack_cobs_frame(msg_type, seq, payload, flags=flags))
        if len(pkt) > 3:
            pkt[len(pkt) // 2] ^= 0x55
            if pkt[len(pkt) // 2] == 0:
                pkt[len(pkt) // 2] = 0x01
        self.sock.sendall(bytes(pkt))

    def close(self) -> None:
        if self.sock is not None:
            self.sock.close()
            self.sock = None


class SerialCobsTransport(PILTransport):
    """Native Windows/Linux pyserial COBS + CRC-16/CCITT transport for T1 ST-LINK VCP."""

    def __init__(
        self, port_name: str, baudrate: int = 921600, *, timeout_s: float = 0.5
    ) -> None:
        self.port_name = port_name
        self.baudrate = int(baudrate)
        self.timeout_s = float(timeout_s)
        self._ser: object | None = None
        self._rx_buf = bytearray()

    def connect(self) -> None:
        import serial

        ser = serial.Serial(
            port=self.port_name,
            baudrate=self.baudrate,
            timeout=self.timeout_s,
            write_timeout=self.timeout_s,
        )
        ser.reset_input_buffer()
        ser.reset_output_buffer()
        self._rx_buf.clear()
        self._ser = ser

    def _read_one_frame(self, deadline: float) -> bytes:
        assert self._ser is not None
        ser = self._ser
        while True:
            nul_idx = self._rx_buf.find(b"\x00")
            if nul_idx >= 0:
                frame = bytes(self._rx_buf[: nul_idx + 1])
                del self._rx_buf[: nul_idx + 1]
                return frame
            if time.perf_counter() >= deadline:
                raise TransportTimeoutError(f"Serial timeout on {self.port_name}")
            waiting = int(ser.in_waiting)  # type: ignore[attr-defined]
            chunk: bytes = ser.read(max(1, waiting))  # type: ignore[attr-defined]
            if not chunk:
                raise TransportTimeoutError(f"Serial EOF/timeout on {self.port_name}")
            self._rx_buf.extend(chunk)

    def exchange(
        self, msg_type: int, seq: int, payload: bytes, flags: int = 0
    ) -> tuple[DecodedFrame, float]:
        assert self._ser is not None
        ser = self._ser
        pkt = pack_cobs_frame(msg_type, seq, payload, flags=flags)
        t0 = time.perf_counter()
        ser.write(pkt)  # type: ignore[attr-defined]
        deadline = t0 + self.timeout_s
        while True:
            raw_cobs = self._read_one_frame(deadline)
            try:
                fr = unpack_cobs_frame(raw_cobs)
            except FrameDecodeError:
                continue
            if fr.seq == seq:
                return fr, (time.perf_counter() - t0) * 1e6

    def send_corrupted(self, msg_type: int, seq: int, payload: bytes, flags: int = 0) -> None:
        assert self._ser is not None
        pkt = bytearray(pack_cobs_frame(msg_type, seq, payload, flags=flags))
        if len(pkt) > 3:
            mid = len(pkt) // 2
            pkt[mid] ^= 0x55
            if pkt[mid] == 0:
                pkt[mid] = 0x01
        self._ser.write(bytes(pkt))  # type: ignore[attr-defined]

    def close(self) -> None:
        self._rx_buf.clear()
        if self._ser is not None:
            self._ser.close()  # type: ignore[attr-defined]
            self._ser = None


class ImpairedTransport(PILTransport):
    """Wraps any PILTransport to inject packet loss, CRC corruption, and added delay/jitter."""

    def __init__(
        self,
        inner: PILTransport,
        *,
        seed: int = 0,
        loss_prob: float = 0.0,
        corrupt_prob: float = 0.0,
        delay_ms: float = 0.0,
        jitter_ms: float = 0.0,
        force_drop_steps: set[int] | None = None,
        force_corrupt_steps: set[int] | None = None,
    ) -> None:
        self.inner = inner
        self.rng = random.Random(seed)
        self.loss_prob = float(loss_prob)
        self.corrupt_prob = float(corrupt_prob)
        self.delay_ms = float(delay_ms)
        self.jitter_ms = float(jitter_ms)
        self.force_drop_steps = force_drop_steps or set()
        self.force_corrupt_steps = force_corrupt_steps or set()
        self.step_idx = 0
        self.dropped_count = 0
        self.corrupted_count = 0

    def connect(self) -> None:
        self.inner.connect()

    def close(self) -> None:
        self.inner.close()

    def exchange(
        self, msg_type: int, seq: int, payload: bytes, flags: int = 0
    ) -> tuple[DecodedFrame, float]:
        from .icd_v4 import MSG_SENSOR

        if msg_type != MSG_SENSOR:
            return self.inner.exchange(msg_type, seq, payload, flags=flags)

        cur = self.step_idx
        self.step_idx += 1

        if self.delay_ms > 0.0 or self.jitter_ms > 0.0:
            extra_ms = max(0.0, self.delay_ms + self.rng.gauss(0.0, self.jitter_ms))
            if extra_ms > 0.0:
                time.sleep(extra_ms * 1e-3)

        if cur in self.force_drop_steps or (
            self.loss_prob > 0.0 and self.rng.random() < self.loss_prob
        ):
            self.dropped_count += 1
            raise TransportTimeoutError(f"Injected packet drop at step={cur}")

        if cur in self.force_corrupt_steps or (
            self.corrupt_prob > 0.0 and self.rng.random() < self.corrupt_prob
        ):
            self.corrupted_count += 1
            if hasattr(self.inner, "send_corrupted"):
                self.inner.send_corrupted(msg_type, seq, payload, flags=flags)
            raise TransportTimeoutError(f"Injected CRC corruption at step={cur}")

        return self.inner.exchange(msg_type, seq, payload, flags=flags)


class ExternalSilServer:
    """Context manager launching ccr_v4_sil_server (native POSIX or WSL2)."""

    def __init__(self, cmd: list[str], *, cwd: Path | None = None, timeout_s: float = 8.0) -> None:
        self.cmd = cmd
        self.cwd = cwd
        self.timeout_s = timeout_s
        self.proc: subprocess.Popen[str] | None = None
        self.port: int = 0

    def start(self) -> None:
        env = os.environ.copy()
        self.proc = subprocess.Popen(
            self.cmd,
            cwd=str(self.cwd) if self.cwd else None,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert self.proc.stdout is not None
        deadline = time.monotonic() + self.timeout_s
        while time.monotonic() < deadline:
            line = self.proc.stdout.readline()
            if not line:
                if self.proc.poll() is not None:
                    err = self.proc.stderr.read() if self.proc.stderr else ""
                    raise RuntimeError(f"SIL server failed ({self.proc.returncode}): {err}")
                continue
            if "port=" in line:
                self.port = int(line.strip().split("port=")[-1])
                return
        raise TimeoutError(f"Timed out waiting for SIL server banner: {self.cmd}")

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=2.0)
        if self.port and self.cmd and self.cmd[0] == "wsl":
            subprocess.run(
                ["wsl", "-d", "Ubuntu", "bash", "-lc", f"pkill -f 'ccr_v4_sil_server.*{self.port}' || true"],
                capture_output=True,
                check=False,
            )

    def kill_and_restart(self, wsl_distro: str | None = "Ubuntu") -> None:
        if self.proc is not None:
            self.proc.kill()
            self.proc.wait(timeout=2.0)
        if wsl_distro:
            subprocess.run(
                ["wsl", "-d", wsl_distro, "bash", "-lc", f"pkill -f 'ccr_v4_sil_server.*{self.port}' || true"],
                capture_output=True,
                check=False,
            )
            time.sleep(0.1)
        self.start()

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.stop()


def get_wsl_host_ip(distro: str = "Ubuntu") -> str:
    """Resolve WSL2 interface IPv4 address for Windows->WSL2 UDP/TCP transport."""
    out = subprocess.check_output(
        ["wsl", "-d", distro, "bash", "-lc", "hostname -I"], text=True
    )
    return out.strip().split()[0]
