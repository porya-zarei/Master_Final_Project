"""Deploy, configure eth0/governor, build ccr_t2_{f32,f64} & parity tools, and verify T2 over UDP."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import paramiko

V4_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = V4_ROOT.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from codes.v4.peh import (
    UdpTransport,
    expected_f32_weights_sha256,
    expected_f64_weights_sha256,
    verify_hello,
)
from codes.v4.peh.icd_v4 import PREC_FLOAT32, PREC_FLOAT64, TGT_T2_RPI5

NPZ_PATH = (
    V4_ROOT.parent / "v3" / "src" / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"
)
OUT_DIR = V4_ROOT / "experiments" / "E046_t2_bringup_golden"

SYNC_FILES: tuple[tuple[Path, str], ...] = (
    (V4_ROOT.parent / "v3" / "embedded" / "ccr_icd.h", "codes/v3/embedded/ccr_icd.h"),
    (V4_ROOT.parent / "v3" / "embedded" / "ccr_math.h", "codes/v3/embedded/ccr_math.h"),
    (V4_ROOT.parent / "v3" / "embedded" / "ccr_math.c", "codes/v3/embedded/ccr_math.c"),
    (V4_ROOT / "icd" / "ccr_icd_v4.h", "codes/v4/icd/ccr_icd_v4.h"),
    (V4_ROOT / "icd" / "ccr_crc_v4.h", "codes/v4/icd/ccr_crc_v4.h"),
    (V4_ROOT / "icd" / "ccr_crc_v4.c", "codes/v4/icd/ccr_crc_v4.c"),
    (V4_ROOT / "icd" / "ccr_controller_v4.h", "codes/v4/icd/ccr_controller_v4.h"),
    (V4_ROOT / "icd" / "ccr_controller_v4.c", "codes/v4/icd/ccr_controller_v4.c"),
    (V4_ROOT / "icd" / "ccr_controller_v4_f64.h", "codes/v4/icd/ccr_controller_v4_f64.h"),
    (V4_ROOT / "icd" / "ccr_controller_v4_f64.c", "codes/v4/icd/ccr_controller_v4_f64.c"),
    (
        V4_ROOT / "targets" / "stm32h563" / "Core" / "Inc" / "ccr_weights_f32.h",
        "codes/v4/targets/stm32h563/Core/Inc/ccr_weights_f32.h",
    ),
    (V4_ROOT / "targets" / "rpi5" / "ccr_weights_f64.h", "codes/v4/targets/rpi5/ccr_weights_f64.h"),
    (V4_ROOT / "targets" / "rpi5" / "ccr_t2_server.c", "codes/v4/targets/rpi5/ccr_t2_server.c"),
    (
        V4_ROOT / "targets" / "rpi5" / "test_t2_f64_parity.c",
        "codes/v4/targets/rpi5/test_t2_f64_parity.c",
    ),
    (V4_ROOT / "targets" / "rpi5" / "Makefile", "codes/v4/targets/rpi5/Makefile"),
)


def ssh_exec(
    client: paramiko.SSHClient, cmd: str, *, sudo_pw: str | None = None, check: bool = True
) -> tuple[int, str, str]:
    """Run one shell command on RPi 5 over SSH and return (exit_code, stdout, stderr)."""
    full_cmd = cmd
    if sudo_pw is not None:
        escaped = cmd.replace("'", "'\"'\"'")
        full_cmd = f"echo '{sudo_pw}' | sudo -S bash -lc '{escaped}'"
    _, stdout, stderr = client.exec_command(full_cmd, timeout=120)
    rc = stdout.channel.recv_exit_status()
    out_s = stdout.read().decode("utf-8", errors="replace")
    err_s = stderr.read().decode("utf-8", errors="replace")
    if check and rc != 0:
        raise RuntimeError(f"SSH cmd failed (rc={rc}): {cmd}\nSTDOUT:\n{out_s}\nSTDERR:\n{err_s}")
    return rc, out_s, err_s


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Deploy & verify CCR V4 T2 (Raspberry Pi 5).")
    ap.add_argument("--ssh-host", default=os.environ.get("CCR_T2_WLAN_IP", "<RPI_WLAN_IP>"))
    ap.add_argument("--ssh-user", default=os.environ.get("CCR_T2_USER", "<T2_USER>"))
    ap.add_argument("--ssh-pass", default=os.environ.get("CCR_T2_PASS", ""))
    ap.add_argument("--eth-alias", default=os.environ.get("CCR_T2_ETH_LINKLOCAL_CIDR", "<RPI_ETH_LINKLOCAL_IP>/16"))
    ap.add_argument("--t2-ip", default=os.environ.get("CCR_T2_ETH_LINKLOCAL_IP", "<RPI_ETH_LINKLOCAL_IP>"))
    ap.add_argument("--port-f32", type=int, default=55400)
    ap.add_argument("--port-f64", type=int, default=55401)
    ap.add_argument("--kernel-tag", choices=("stock", "rt"), default="stock")
    args = ap.parse_args(argv)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    remote_root = os.environ.get("CCR_T2_HOME", "$HOME/ccr_v4_t2")

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(args.ssh_host, username=args.ssh_user, password=args.ssh_pass, timeout=10)
    try:
        # 1. Configure secondary link-local IP alias on eth0 for direct Windows Ethernet link
        _, ip_out, _ = ssh_exec(client, "ip -4 addr show dev eth0")
        alias_ip = args.eth_alias.split("/")[0]
        if alias_ip not in ip_out:
            ssh_exec(
                client,
                f"ip addr add {args.eth_alias} dev eth0",
                sudo_pw=args.ssh_pass,
            )

        # 2. Set all CPUs to performance governor
        ssh_exec(
            client,
            "for f in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do "
            "echo performance > \"$f\"; done",
            sudo_pw=args.ssh_pass,
        )

        # 3. Upload pinned C99 source files over SFTP
        ssh_exec(
            client,
            f"mkdir -p {remote_root}/codes/v3/embedded {remote_root}/codes/v4/icd "
            f"{remote_root}/codes/v4/targets/stm32h563/Core/Inc {remote_root}/codes/v4/targets/rpi5",
        )
        sftp = client.open_sftp()
        try:
            for local_p, rel_p in SYNC_FILES:
                sftp.put(str(local_p), f"{remote_root}/{rel_p}")
        finally:
            sftp.close()

        # 4. Build ccr_t2_f32, ccr_t2_f64, and test_t2_f64_parity
        t2_dir = f"{remote_root}/codes/v4/targets/rpi5"
        _, build_out, _ = ssh_exec(client, f"make -C {t2_dir} clean all")

        # 5. Inspect OS, kernel, isolated CPUs, throttled, thermal, and binary SHA-256
        _, env_out, _ = ssh_exec(
            client,
            f"echo UNAME=$(uname -a); "
            f"echo ISOLATED=$(cat /sys/devices/system/cpu/isolated 2>/dev/null || true); "
            f"echo GOV=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor); "
            f"echo THROTTLED=$(vcgencmd get_throttled); "
            f"echo TEMP=$(vcgencmd measure_temp); "
            f"echo CLOCK=$(vcgencmd measure_clock arm); "
            f"echo GCC=$(gcc --version | head -n 1); "
            f"echo ETH=$(ip -4 -br addr show dev eth0); "
            f"sha256sum {t2_dir}/ccr_t2_f32 {t2_dir}/ccr_t2_f64 {t2_dir}/test_t2_f64_parity",
        )
        # Archive exact /proc/config.gz SHA-256
        _, cfg_sha_out, _ = ssh_exec(
            client,
            "if [ -f /proc/config.gz ]; then zcat /proc/config.gz | sha256sum; "
            "elif [ -f /boot/config-$(uname -r) ]; then sha256sum /boot/config-$(uname -r); "
            "else echo unavailable; fi",
        )

        # Parse binary hashes
        bin_hashes: dict[str, str] = {}
        for line in env_out.splitlines():
            if line.strip().endswith(("ccr_t2_f32", "ccr_t2_f64", "test_t2_f64_parity")):
                parts = line.split()
                if len(parts) == 2:
                    bin_hashes[Path(parts[1]).name] = parts[0]

        # 6. Smoke-test both ccr_t2_f32 & ccr_t2_f64 over direct Ethernet eth0 UDP
        exp_f32_wgt = expected_f32_weights_sha256(NPZ_PATH)
        exp_f64_wgt = expected_f64_weights_sha256(NPZ_PATH)

        cpu_arg = "3"
        ssh_exec(
            client,
            "pkill -x ccr_t2_f32 || true; pkill -x ccr_t2_f64 || true",
            sudo_pw=args.ssh_pass,
            check=False,
        )
        ssh_exec(
            client,
            f"nohup {t2_dir}/ccr_t2_f32 --port {args.port_f32} --cpu {cpu_arg} --prio 80 "
            f"> /tmp/ccr_t2_f32.log 2>&1 < /dev/null &",
            sudo_pw=args.ssh_pass,
        )
        ssh_exec(
            client,
            f"nohup {t2_dir}/ccr_t2_f64 --port {args.port_f64} --cpu {cpu_arg} --prio 80 "
            f"> /tmp/ccr_t2_f64.log 2>&1 < /dev/null &",
            sudo_pw=args.ssh_pass,
        )
        time.sleep(0.6)

        udp_results: dict[str, Any] = {}
        for label, port, prec, wsha, bname in (
            ("f32", args.port_f32, PREC_FLOAT32, exp_f32_wgt, "ccr_t2_f32"),
            ("f64", args.port_f64, PREC_FLOAT64, exp_f64_wgt, "ccr_t2_f64"),
        ):
            utr = UdpTransport(args.t2_ip, port, timeout_s=2.0)
            utr.connect()
            try:
                hello = utr.send_hello(seq=1)
                verify_hello(
                    hello,
                    expected_weights_sha=wsha,
                    expected_target_id=TGT_T2_RPI5,
                    expected_precision=prec,
                    expected_binary_sha=bin_hashes[bname],
                )
                rtts = [utr.ping_heartbeat(10 + k)[4] for k in range(20)]
                udp_results[label] = {
                    "target_id": hello.target_id,
                    "precision": hello.precision,
                    "clock_hz": hello.clock_hz,
                    "rt_flags_mask": hello.build_flags_crc32,
                    "binary_sha256": hello.binary_sha256,
                    "weights_sha256": hello.weights_sha256,
                    "compiler_id": hello.compiler_id,
                    "hb_mean_rtt_us": round(sum(rtts) / len(rtts), 2),
                    "hb_max_rtt_us": round(max(rtts), 2),
                }
            finally:
                utr.close()

        _, srv_logs, _ = ssh_exec(client, "cat /tmp/ccr_t2_f32.log; cat /tmp/ccr_t2_f64.log")

        report = {
            "kernel_tag": args.kernel_tag,
            "t2_ip_eth0": args.t2_ip,
            "ssh_host_wlan0": args.ssh_host,
            "build_stdout": build_out.strip(),
            "env_lines": env_out.splitlines(),
            "kernel_config_sha256": cfg_sha_out.strip(),
            "binary_sha256": bin_hashes,
            "udp_hello_and_heartbeat": udp_results,
            "server_startup_logs": srv_logs.splitlines(),
            "makefile_sha256": hashlib.sha256(
                (V4_ROOT / "targets" / "rpi5" / "Makefile").read_bytes()
            ).hexdigest(),
        }
        out_json = OUT_DIR / f"t2_env_{args.kernel_tag}.json"
        out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
