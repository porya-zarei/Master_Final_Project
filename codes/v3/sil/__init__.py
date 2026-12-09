"""SIL lockstep harness for CCR v3 external UDP/serial controller verification (`Part C6`)."""

import sys
from pathlib import Path

_SRC_ROOT = str(Path(__file__).resolve().parents[1] / "src")
if _SRC_ROOT not in sys.path:
    sys.path.insert(0, _SRC_ROOT)

from sil.link_impairments import LinkImpairmentConfig, LinkWatchdogTracker  # noqa: E402
from sil.protocol import (  # noqa: E402
    FRAME_MAGIC,
    FRAME_VERSION,
    MSG_PING,
    MSG_RESET_REQ,
    MSG_STEP_REQ,
    MSG_STEP_RESP,
    compute_crc32,
    pack_cmd_payload,
    pack_frame,
    pack_meas_payload,
    pack_reset_payload,
    unpack_cmd_payload,
    unpack_frame,
    unpack_meas_payload,
    unpack_reset_payload,
)
from sil.runner import (  # noqa: E402
    ExternalControllerServerProcess,
    SILEpisodeResult,
    UDPControllerClient,
    run_sil_episode,
)

__all__ = [
    "ExternalControllerServerProcess",
    "FRAME_MAGIC",
    "FRAME_VERSION",
    "LinkImpairmentConfig",
    "LinkWatchdogTracker",
    "MSG_PING",
    "MSG_RESET_REQ",
    "MSG_STEP_REQ",
    "MSG_STEP_RESP",
    "SILEpisodeResult",
    "UDPControllerClient",
    "compute_crc32",
    "pack_cmd_payload",
    "pack_frame",
    "pack_meas_payload",
    "pack_reset_payload",
    "run_sil_episode",
    "unpack_cmd_payload",
    "unpack_frame",
    "unpack_meas_payload",
    "unpack_reset_payload",
]
