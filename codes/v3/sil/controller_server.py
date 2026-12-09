"""External UDP controller process wrapping `CCRController` with ICD_V3 framing."""

from __future__ import annotations

import argparse
import socket
import sys
from pathlib import Path

V3_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = V3_ROOT / "src"
SIL_ROOT = V3_ROOT
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
if str(SIL_ROOT) not in sys.path:
    sys.path.insert(0, str(SIL_ROOT))

from adcs.deploy import CCRController  # noqa: E402
from adcs.deploy.controller import DEFAULT_WEIGHTS_NPZ  # noqa: E402
from sil.protocol import (  # noqa: E402
    MSG_PING,
    MSG_RESET_REQ,
    MSG_STEP_REQ,
    MSG_STEP_RESP,
    WIRE_FLAG_INT8_ACTOR,
    WIRE_FLAG_ZERO_RESIDUAL,
    pack_cmd_payload,
    pack_frame,
    unpack_frame,
    unpack_meas_payload,
    unpack_reset_payload,
)


def serve_udp(
    host: str = "127.0.0.1",
    port: int = 0,
    *,
    precision: str = "float32",
    weights_npz: Path = DEFAULT_WEIGHTS_NPZ,
) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((host, port))
    bound_port = int(sock.getsockname()[1])
    ctrl: CCRController | None = None
    active_cfg: tuple[bool, bool] | None = None

    print(f"CCR_PY_SIL_READY port={bound_port}", flush=True)
    while True:
        data, cli = sock.recvfrom(4096)
        try:
            frame = unpack_frame(data)
        except ValueError:
            continue
        zero_res = bool(frame.flags & WIRE_FLAG_ZERO_RESIDUAL)
        int8_act = bool(frame.flags & WIRE_FLAG_INT8_ACTOR)

        if frame.msg_type == MSG_RESET_REQ:
            t0, q0, w0 = unpack_reset_payload(frame.payload)
            if ctrl is None or active_cfg != (zero_res, int8_act):
                ctrl = CCRController(
                    weights_npz,
                    precision=precision,  # type: ignore[arg-type]
                    zero_residual=zero_res,
                    int8_actor=int8_act,
                )
                active_cfg = (zero_res, int8_act)
            ctrl.reset(q_ib_init=q0, omega_init=w0, time_s=t0)
            sock.sendto(pack_frame(MSG_PING, frame.seq_num, b"", flags=frame.flags), cli)
        elif frame.msg_type == MSG_STEP_REQ:
            if ctrl is None:
                ctrl = CCRController(
                    weights_npz,
                    precision=precision,  # type: ignore[arg-type]
                    zero_residual=zero_res,
                    int8_actor=int8_act,
                )
                active_cfg = (zero_res, int8_act)
            dm, dt_s = unpack_meas_payload(frame.payload)
            cmd = ctrl.step(dm, dt_s)
            sock.sendto(
                pack_frame(MSG_STEP_RESP, frame.seq_num, pack_cmd_payload(cmd), flags=frame.flags),
                cli,
            )
        elif frame.msg_type == MSG_PING:
            sock.sendto(pack_frame(MSG_PING, frame.seq_num, b"", flags=frame.flags), cli)


def main() -> int:
    parser = argparse.ArgumentParser(description="CCR v3 external UDP SIL controller server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--precision", choices=("float32", "float64"), default="float32")
    args = parser.parse_args()
    serve_udp(args.host, args.port, precision=args.precision)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
