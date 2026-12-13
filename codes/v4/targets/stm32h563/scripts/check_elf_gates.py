"""Post-link ELF gate checker for T1 NUCLEO-H563ZI firmware.

Fails the build if any soft-float double-precision helper symbol (__aeabi_d*,
__adddf3, etc.) or heap allocator symbol (malloc, calloc, realloc, free, _sbrk)
appears anywhere in the linked ELF. Emits size/section/hash JSON report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

SOFT_DOUBLE_RE = re.compile(
    r"(__aeabi_d\w+|__adddf3|__subdf3|__muldf3|__divdf3|__floatsidf|__floatunsidf|"
    r"__fixdfsi|__fixunsdfsi|__extendsfdf2|__truncdfsf2|__cmpdf2|__eqdf2|__nedf2|"
    r"__ltdf2|__ledf2|__gtdf2|__gedf2)"
)
HEAP_SYM_RE = re.compile(r"\b(malloc|calloc|realloc|free|_sbrk|_malloc_r|_free_r)\b")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", type=Path, required=True)
    ap.add_argument("--bin", type=Path, required=True)
    ap.add_argument("--nm", type=Path, required=True)
    ap.add_argument("--objdump", type=Path, required=True)
    ap.add_argument("--size", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    nm_out = subprocess.run(
        [str(args.nm), "-n", str(args.elf)], check=True, capture_output=True, text=True
    ).stdout
    objdump_out = subprocess.run(
        [str(args.objdump), "-t", str(args.elf)], check=True, capture_output=True, text=True
    ).stdout
    size_out = subprocess.run(
        [str(args.size), "-A", str(args.elf)], check=True, capture_output=True, text=True
    ).stdout
    size_berkeley = subprocess.run(
        [str(args.size), str(args.elf)], check=True, capture_output=True, text=True
    ).stdout

    double_hits = sorted(set(SOFT_DOUBLE_RE.findall(nm_out + "\n" + objdump_out)))
    heap_hits = sorted(set(HEAP_SYM_RE.findall(nm_out + "\n" + objdump_out)))

    sections: dict[str, int] = {}
    for line in size_out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith(".") and parts[1].isdigit():
            sections[parts[0]] = int(parts[1])

    berkeley_nums: dict[str, int] = {}
    blines = [ln.strip() for ln in size_berkeley.splitlines() if ln.strip()]
    if len(blines) >= 2:
        vals = blines[1].split()
        if len(vals) >= 4:
            berkeley_nums = {
                "text": int(vals[0]),
                "data": int(vals[1]),
                "bss": int(vals[2]),
                "dec": int(vals[3]),
            }

    flash_end_addr: int | None = None
    for line in nm_out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] == "__flash_image_end__":
            flash_end_addr = int(parts[0], 16)
            break

    bin_size = args.bin.stat().st_size
    expected_bin_size = (flash_end_addr - 0x08000000) if flash_end_addr is not None else -1
    bin_span_ok = bin_size == expected_bin_size

    report = {
        "elf": str(args.elf),
        "bin": str(args.bin),
        "elf_sha256": _sha256(args.elf),
        "bin_sha256": _sha256(args.bin),
        "bin_size_bytes": bin_size,
        "flash_image_end_bytes": expected_bin_size,
        "bin_span_matches_flash_end": bin_span_ok,
        "soft_double_symbols": double_hits,
        "heap_symbols": heap_hits,
        "zero_soft_double_pass": (len(double_hits) == 0),
        "zero_heap_pass": (len(heap_hits) == 0),
        "berkeley_size": berkeley_nums,
        "sections": sections,
        "stack_reserved_bytes": 16384,
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))

    if double_hits:
        raise RuntimeError(f"ELF gate FAILED: soft-double symbols found: {double_hits}")
    if heap_hits:
        raise RuntimeError(f"ELF gate FAILED: heap symbols found: {heap_hits}")
    if not bin_span_ok:
        raise RuntimeError(
            f"ELF gate FAILED: bin_size_bytes ({bin_size}) != __flash_image_end__ - 0x08000000 ({expected_bin_size})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
