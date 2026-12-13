"""Export a10_seed90001_actor.npz float32 weights into C99 flash array header for T1."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

V4_ROOT = Path(__file__).resolve().parents[1]
V3_ROOT = V4_ROOT.parent / "v3"
NPZ_PATH = V3_ROOT / "src" / "adcs" / "deploy" / "artifacts" / "a10_seed90001_actor.npz"
OUT_PATH = V4_ROOT / "targets" / "stm32h563" / "Core" / "Inc" / "ccr_weights_f32.h"

EXPECTED_SHA256 = "9488a11252532cfa2e84c282c48512f1ccfa0a3dc60c68ee253235e69c689651"


def _fmt_array(name: str, arr: np.ndarray) -> str:
    arr32 = np.ascontiguousarray(arr, dtype="<f4")
    if arr32.ndim == 2:
        rows, cols = arr32.shape
        lines = [f"static const float {name}[{rows}][{cols}] = {{"]
        for r in range(rows):
            vals = ", ".join(f"{float(v):.9g}f" for v in arr32[r])
            comma = "," if r + 1 < rows else ""
            lines.append(f"    {{{vals}}}{comma}")
        lines.append("};")
        return "\n".join(lines)
    flat = arr32.ravel()
    vals = ", ".join(f"{float(v):.9g}f" for v in flat)
    return f"static const float {name}[{flat.size}] = {{{vals}}};"


def main() -> int:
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
        arr = np.ascontiguousarray(data[k_npz], dtype="<f4")
        h.update(arr.tobytes(order="C"))
        arrays.append((k_c, arr))

    digest = h.hexdigest()
    if digest != EXPECTED_SHA256:
        raise RuntimeError(f"Weight SHA-256 mismatch: {digest} != {EXPECTED_SHA256}")

    digest_bytes = ", ".join(f"0x{b:02X}u" for b in h.digest())
    header = [
        "/* Auto-generated from a10_seed90001_actor.npz (float32). DO NOT EDIT. */",
        "#ifndef CCR_WEIGHTS_F32_H",
        "#define CCR_WEIGHTS_F32_H",
        "",
        "#include <stdint.h>",
        "",
        "#define CCR_OBS_DIM    30",
        "#define CCR_H1_DIM     64",
        "#define CCR_H2_DIM     64",
        "#define CCR_ACTION_DIM 3",
        "",
        f"static const uint8_t ccr_weights_f32_sha256[32] = {{ {digest_bytes} }};",
        "",
    ]
    for k_c, arr in arrays:
        header.append(_fmt_array(k_c, arr))
    header.append("")
    header.append("#endif /* CCR_WEIGHTS_F32_H */")

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text("\n".join(header) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_PATH} (sha256={digest})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
