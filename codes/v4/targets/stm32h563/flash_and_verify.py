"""Flash NUCLEO-H563ZI via STM32_Programmer_CLI, verify read-back & TZEN=0, and run HELLO handshake."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

V4_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = V4_ROOT.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from codes.v4.peh.icd_v4 import (
    PREC_FLOAT32,
    TGT_T1_STM32H5,
    expected_f32_weights_sha256,
)
from codes.v4.peh.transport import SerialCobsTransport

PROGRAMMER_CLI = Path(
    r"D:\Apps\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe"
)
BUILD_DIR = Path(__file__).resolve().parent / "build"
BIN_PATH = BUILD_DIR / "ccr_v4_t1.bin"
ELF_PATH = BUILD_DIR / "ccr_v4_t1.elf"
GATES_JSON = BUILD_DIR / "elf_gates_report.json"
NPZ_PATH = REPO_ROOT / "codes" / "v3" / "src" / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"
LOG_OUT = V4_ROOT / "experiments" / "E045_t1_bringup_golden" / "flash_verify_log.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    if not BIN_PATH.is_file() or not ELF_PATH.is_file():
        raise FileNotFoundError(f"Missing firmware build artifacts in {BUILD_DIR}")
    if not PROGRAMMER_CLI.is_file():
        raise FileNotFoundError(f"STM32_Programmer_CLI.exe not found at {PROGRAMMER_CLI}")

    gates = json.loads(GATES_JSON.read_text(encoding="utf-8"))
    if not (gates["zero_soft_double_pass"] and gates["zero_heap_pass"] and gates["bin_span_matches_flash_end"]):
        raise RuntimeError(f"ELF gates failed before flashing: {gates}")

    ver_res = subprocess.run(
        [str(PROGRAMMER_CLI), "--version"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    ob_res = subprocess.run(
        [str(PROGRAMMER_CLI), "-c", "port=SWD", "mode=NORMAL", "-ob", "displ"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    tzen_m = re.search(r"TZEN\s*:\s*(0x[0-9A-Fa-f]+)\s*\(([^)]+)\)", ob_res.stdout)
    tzen_val = tzen_m.group(1) if tzen_m else "UNKNOWN"
    tzen_desc = tzen_m.group(2) if tzen_m else "UNKNOWN"
    if tzen_val.upper() != "0XC3":
        raise RuntimeError(f"Expected TZEN=0xC3 (TrustZone disabled), got {tzen_val} ({tzen_desc})")

    flash_res = subprocess.run(
        [
            str(PROGRAMMER_CLI),
            "-c",
            "port=SWD",
            "mode=NORMAL",
            "-w",
            str(BIN_PATH),
            "0x08000000",
            "-v",
            "-rst",
        ],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if "File download complete" not in flash_res.stdout or "Download verified successfully" not in flash_res.stdout:
        raise RuntimeError(f"Flash/verify output unexpected:\n{flash_res.stdout}\n{flash_res.stderr}")

    # Allow STLINK VCP + MCU boot + flash SHA-256 computation
    time.sleep(0.8)

    bin_sha = _sha256(BIN_PATH)
    elf_sha = _sha256(ELF_PATH)
    exp_w_sha = expected_f32_weights_sha256(NPZ_PATH)

    tr = SerialCobsTransport("COM18", baudrate=921600, timeout_s=2.0)
    tr.connect()
    try:
        hello = tr.send_hello(seq=1)
        r_t1, r_t2, r_t3, t4, rtt_us = tr.ping_heartbeat(seq=2)
    finally:
        tr.close()

    assert hello.target_id == TGT_T1_STM32H5, f"target_id mismatch: {hello.target_id}"
    assert hello.precision == PREC_FLOAT32, f"precision mismatch: {hello.precision}"
    assert hello.clock_hz == 250_000_000, f"clock_hz mismatch: {hello.clock_hz}"
    assert hello.weights_sha256 == exp_w_sha, (
        f"weights_sha256 mismatch: {hello.weights_sha256} != {exp_w_sha}"
    )
    assert hello.binary_sha256 == bin_sha, (
        f"binary_sha256 mismatch: {hello.binary_sha256} != {bin_sha}"
    )

    log = {
        "programmer_cli": str(PROGRAMMER_CLI),
        "programmer_version": ver_res.stdout.strip().splitlines()[-1],
        "tzen": {"value": tzen_val, "description": tzen_desc},
        "elf_sha256": elf_sha,
        "bin_sha256": bin_sha,
        "bin_size_bytes": BIN_PATH.stat().st_size,
        "flash_verified": True,
        "com_port": "COM18",
        "baudrate": 921600,
        "hello": {
            "protocol_version": hello.protocol_version,
            "target_id": hello.target_id,
            "precision": hello.precision,
            "arm_mode": hello.arm_mode,
            "clock_hz": hello.clock_hz,
            "uptime_us": hello.uptime_us,
            "git_commit": hello.git_commit,
            "compiler_id": hello.compiler_id,
            "binary_sha256": hello.binary_sha256,
            "weights_sha256": hello.weights_sha256,
        },
        "heartbeat": {
            "t1_host_tx_us": r_t1,
            "t2_tgt_rx_us": r_t2,
            "t3_tgt_tx_us": r_t3,
            "t4_host_rx_us": t4,
            "rtt_us": rtt_us,
        },
    }
    LOG_OUT.parent.mkdir(parents=True, exist_ok=True)
    LOG_OUT.write_text(json.dumps(log, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(log, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
