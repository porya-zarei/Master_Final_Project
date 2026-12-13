"""Export a10_seed90001_actor.npz float32/float64 weights into C99 static array headers."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import numpy as np

V4_ROOT = Path(__file__).resolve().parents[1]
V3_ROOT = V4_ROOT.parent / "v3"
NPZ_PATH = V3_ROOT / "src" / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"
DEFAULT_OUT_F32 = V4_ROOT / "targets" / "stm32h563" / "Core" / "Inc" / "ccr_weights_f32.h"
DEFAULT_OUT_F64 = V4_ROOT / "targets" / "rpi5" / "ccr_weights_f64.h"

EXPECTED_F32_SHA256 = "9488a11252532cfa2e84c282c48512f1ccfa0a3dc60c68ee253235e69c689651"


def _fmt_array(name: str, arr: np.ndarray, *, precision: str) -> str:
    c_type = "double" if precision == "f64" else "float"
    fmt = (lambda v: f"{float(v):.17g}") if precision == "f64" else (lambda v: f"{float(v):.9g}f")
    if arr.ndim == 2:
        rows, cols = arr.shape
        lines = [f"static const {c_type} {name}[{rows}][{cols}] = {{"]
        for r in range(rows):
            vals = ", ".join(fmt(v) for v in arr[r])
            comma = "," if r + 1 < rows else ""
            lines.append(f"    {{{vals}}}{comma}")
        lines.append("};")
        return "\n".join(lines)
    flat = arr.ravel()
    vals = ", ".join(fmt(v) for v in flat)
    return f"static const {c_type} {name}[{flat.size}] = {{{vals}}};"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Export CCR v3 actor weights to C99 header.")
    ap.add_argument("--precision", choices=("f32", "f64"), default="f32")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)

    precision: str = args.precision
    out_path: Path = args.out or (DEFAULT_OUT_F64 if precision == "f64" else DEFAULT_OUT_F32)
    dtype = "<f8" if precision == "f64" else "<f4"

    data = np.load(NPZ_PATH)
    keys = [
        ("w1", "ccr_w_w1"),
        ("b1", "ccr_w_b1"),
        ("w2", "ccr_w_w2"),
        ("b2", "ccr_w_b2"),
        ("w_mean", "ccr_w_wm"),
        ("b_mean", "ccr_w_bm"),
    ]

    h = hashlib.sha256()
    arrays: list[tuple[str, np.ndarray]] = []
    for k_npz, k_c in keys:
        arr = np.ascontiguousarray(data[k_npz], dtype=dtype)
        h.update(arr.tobytes(order="C"))
        arrays.append((k_c, arr))

    digest = h.hexdigest()
    if precision == "f32" and digest != EXPECTED_F32_SHA256:
        raise RuntimeError(f"Weight SHA-256 mismatch: {digest} != {EXPECTED_F32_SHA256}")

    guard = "CCR_WEIGHTS_F64_H" if precision == "f64" else "CCR_WEIGHTS_F32_H"
    sha_sym = "ccr_weights_f64_sha256" if precision == "f64" else "ccr_weights_f32_sha256"
    prec_label = "float64" if precision == "f64" else "float32"
    digest_bytes = ", ".join(f"0x{b:02X}u" for b in h.digest())
    header = [
        f"/* Auto-generated from a10_seed90001_actor.npz ({prec_label}). DO NOT EDIT. */",
        f"#ifndef {guard}",
        f"#define {guard}",
        "",
        "#include <stdint.h>",
        "",
        "#define CCR_OBS_DIM    30",
        "#define CCR_H1_DIM     64",
        "#define CCR_H2_DIM     64",
        "#define CCR_ACTION_DIM 3",
        "",
        f"static const uint8_t {sha_sym}[32] = {{ {digest_bytes} }};",
        "",
    ]
    for k_c, arr in arrays:
        header.append(_fmt_array(k_c, arr, precision=precision))
    header.append("")
    header.append(f"#endif /* {guard} */")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(header) + "\n", encoding="utf-8")
    print(f"Wrote {out_path} ({prec_label}, sha256={digest})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
