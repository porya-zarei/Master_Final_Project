"""Fetch and pin official STMicroelectronics STM32CubeH5 v1.7.0 modular repositories."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
THIRD_PARTY = ROOT / "third_party"

PACKAGES = [
    (
        "cmsis_core",
        "https://github.com/STMicroelectronics/cmsis_core.git",
        "v5.9.0_20250520",
        ["Include/core_cm33.h", "Include/cmsis_gcc.h"],
    ),
    (
        "cmsis-device-h5",
        "https://github.com/STMicroelectronics/cmsis-device-h5.git",
        "v1.7.0",
        [
            "Include/stm32h563xx.h",
            "Source/Templates/gcc/startup_stm32h563xx.s",
            "Source/Templates/system_stm32h5xx.c",
        ],
    ),
    (
        "stm32h5xx-hal-driver",
        "https://github.com/STMicroelectronics/stm32h5xx-hal-driver.git",
        "v1.7.0",
        ["Inc/stm32h5xx_hal.h", "Src/stm32h5xx_hal.c"],
    ),
]


def _run(cmd: list[str], cwd: Path | None = None) -> str:
    res = subprocess.run(
        cmd, cwd=str(cwd) if cwd else None, check=True, capture_output=True, text=True
    )
    return res.stdout.strip()


def main() -> int:
    THIRD_PARTY.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, object] = {"cubeh5_release": "v1.7.0", "packages": {}}
    pkgs: dict[str, dict[str, object]] = {}

    for name, url, tag, required_files in PACKAGES:
        dst = THIRD_PARTY / name
        if not (dst / ".git").exists():
            _run(["git", "clone", "--depth", "1", "--branch", tag, url, str(dst)])
        else:
            current_tag = _run(["git", "describe", "--tags", "--exact-match", "HEAD"], cwd=dst)
            if current_tag != tag:
                _run(["git", "fetch", "--depth", "1", "origin", "tag", tag], cwd=dst)
                _run(["git", "checkout", tag], cwd=dst)

        commit_sha = _run(["git", "rev-parse", "HEAD"], cwd=dst)
        missing = [rel for rel in required_files if not (dst / rel).is_file()]
        if missing:
            raise FileNotFoundError(f"{name}@{tag} missing required files: {missing}")

        pkgs[name] = {
            "url": url,
            "tag": tag,
            "commit_sha": commit_sha,
            "verified_files": required_files,
        }

    manifest["packages"] = pkgs
    out = THIRD_PARTY / "PINNED_CUBEH5_MANIFEST.json"
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
