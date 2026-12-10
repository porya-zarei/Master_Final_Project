"""Actor weight export to pure NumPy (.npz) and ONNX IR v8 / opset 17 protobuf (.onnx).

Pure Python + NumPy only (zero torch/scipy/onnxruntime dependencies required).
Links exported hashes cleanly to `P10_SEALED_MANIFEST.json`.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

V3_ROOT = Path(__file__).resolve().parents[3]
REPO_ROOT = V3_ROOT.parent.parent
MANIFEST_PATH = V3_ROOT / "docs" / "p10_prep" / "P10_SEALED_MANIFEST.json"
DEFAULT_CKPT_DIR = (
    V3_ROOT
    / "experiments"
    / "E040_p8_kulhavy_retrain_and_fresh_val"
    / "checkpoints"
    / "A10a_clean_obs"
    / "seed_90001"
)
DEFAULT_OUT_DIR = Path(__file__).resolve().parent / "artifacts"

WEIGHT_KEYS = ("w1", "b1", "w2", "b2", "w_mean", "b_mean")


def _rel_or_posix(path: Path) -> str:
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def weights_digest(weights: dict[str, NDArray[np.float64]]) -> str:
    """Compute canonical float64 contiguous SHA-256 matching TorchMLPResidualPolicy.save."""
    h = hashlib.sha256()
    for key in WEIGHT_KEYS:
        h.update(np.ascontiguousarray(weights[key], dtype=np.float64).tobytes())
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Minimal spec-compliant Protobuf wire encoder/decoder (ONNX IR v8 / opset 17)
# ---------------------------------------------------------------------------


def _varint(val: int) -> bytes:
    if val < 0:
        val &= (1 << 64) - 1
    out = bytearray()
    while True:
        byte = val & 0x7F
        val >>= 7
        if val:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            break
    return bytes(out)


def _tag_bytes(field: int, payload: bytes) -> bytes:
    return _varint((field << 3) | 2) + _varint(len(payload)) + payload


def _tag_str(field: int, text: str) -> bytes:
    return _tag_bytes(field, text.encode("utf-8"))


def _tag_int64(field: int, val: int) -> bytes:
    return _varint((field << 3) | 0) + _varint(val)


def _onnx_tensor_proto(name: str, arr: NDArray[np.float32]) -> bytes:
    # TensorProto: dims=1 (repeated int64, packed/unpacked), data_type=2 (int32, FLOAT=1),
    # name=8 (string), raw_data=9 (bytes)
    parts = [_tag_int64(1, int(d)) for d in arr.shape]
    parts.append(_tag_int64(2, 1))  # TensorProto.DataType.FLOAT = 1
    parts.append(_tag_str(8, name))
    raw = np.ascontiguousarray(arr, dtype="<f4").tobytes()
    parts.append(_tag_bytes(9, raw))
    return b"".join(parts)


def _onnx_value_info_float(name: str, dims: tuple[int, ...]) -> bytes:
    # ValueInfoProto: name=1, type=2 (TypeProto: tensor_type=1 -> elem_type=1, shape=2)
    shape_parts = b"".join(_tag_bytes(1, _tag_int64(1, int(d))) for d in dims)
    tensor_type = _tag_int64(1, 1) + _tag_bytes(2, shape_parts)
    type_proto = _tag_bytes(1, tensor_type)
    return _tag_str(1, name) + _tag_bytes(2, type_proto)


def _onnx_attr_int(name: str, value: int) -> bytes:
    # AttributeProto: name=1, i=3 (int64), type=20 (INT=2)
    return _tag_str(1, name) + _tag_int64(3, value) + _tag_int64(20, 2)


def _onnx_node_proto(
    op_type: str,
    inputs: list[str],
    outputs: list[str],
    name: str,
    attrs: list[bytes] | None = None,
) -> bytes:
    # NodeProto: input=1, output=2, name=3, op_type=4, attribute=5
    parts = [_tag_str(1, inp) for inp in inputs]
    parts.extend(_tag_str(2, out) for out in outputs)
    parts.append(_tag_str(3, name))
    parts.append(_tag_str(4, op_type))
    if attrs:
        parts.extend(_tag_bytes(5, a) for a in attrs)
    return b"".join(parts)


def encode_mlp_onnx(weights: dict[str, NDArray[np.float64]]) -> bytes:
    """Encode 30->64->64->3 ReLU+Tanh actor MLP as ONNX IR v8 / opset 17 protobuf."""
    w1 = np.ascontiguousarray(weights["w1"], dtype=np.float32)
    b1 = np.ascontiguousarray(weights["b1"], dtype=np.float32)
    w2 = np.ascontiguousarray(weights["w2"], dtype=np.float32)
    b2 = np.ascontiguousarray(weights["b2"], dtype=np.float32)
    wm = np.ascontiguousarray(weights["w_mean"], dtype=np.float32)
    bm = np.ascontiguousarray(weights["b_mean"], dtype=np.float32)

    nodes = [
        _onnx_node_proto(
            "Gemm",
            ["obs", "w1", "b1"],
            ["z1"],
            "fc1",
            attrs=[_onnx_attr_int("transB", 1)],
        ),
        _onnx_node_proto("Relu", ["z1"], ["h1"], "relu1"),
        _onnx_node_proto(
            "Gemm",
            ["h1", "w2", "b2"],
            ["z2"],
            "fc2",
            attrs=[_onnx_attr_int("transB", 1)],
        ),
        _onnx_node_proto("Relu", ["z2"], ["h2"], "relu2"),
        _onnx_node_proto(
            "Gemm",
            ["h2", "w_mean", "b_mean"],
            ["z_out"],
            "fc_out",
            attrs=[_onnx_attr_int("transB", 1)],
        ),
        _onnx_node_proto("Tanh", ["z_out"], ["action_norm"], "tanh_out"),
    ]
    inits = [
        _onnx_tensor_proto("w1", w1),
        _onnx_tensor_proto("b1", b1),
        _onnx_tensor_proto("w2", w2),
        _onnx_tensor_proto("b2", b2),
        _onnx_tensor_proto("w_mean", wm),
        _onnx_tensor_proto("b_mean", bm),
    ]
    inp = _onnx_value_info_float("obs", (1, int(w1.shape[1])))
    out = _onnx_value_info_float("action_norm", (1, int(wm.shape[0])))

    # GraphProto: node=1, name=2, initializer=5, input=11, output=12
    graph_parts = [_tag_bytes(1, n) for n in nodes]
    graph_parts.append(_tag_str(2, "A10_ccr_v3_actor_seed90001"))
    graph_parts.extend(_tag_bytes(5, t) for t in inits)
    graph_parts.append(_tag_bytes(11, inp))
    graph_parts.append(_tag_bytes(12, out))
    graph_bytes = b"".join(graph_parts)

    # OperatorSetIdProto: domain=1 (""), version=2 (17)
    opset_bytes = _tag_str(1, "") + _tag_int64(2, 17)

    # ModelProto: ir_version=1 (8), producer_name=2, model_version=5, graph=7, opset_import=8
    model_parts = [
        _tag_int64(1, 8),
        _tag_str(2, "ccr-v3-deploy-export"),
        _tag_int64(5, 3),
        _tag_bytes(7, graph_bytes),
        _tag_bytes(8, opset_bytes),
    ]
    return b"".join(model_parts)


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    shift = 0
    val = 0
    while True:
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7


def _iter_fields(buf: bytes) -> list[tuple[int, int, Any]]:
    pos = 0
    out: list[tuple[int, int, Any]] = []
    n = len(buf)
    while pos < n:
        tag, pos = _read_varint(buf, pos)
        field = tag >> 3
        wire = tag & 0x7
        if wire == 0:
            val, pos = _read_varint(buf, pos)
            out.append((field, wire, val))
        elif wire == 2:
            length, pos = _read_varint(buf, pos)
            out.append((field, wire, buf[pos : pos + length]))
            pos += length
        elif wire == 1:
            out.append((field, wire, buf[pos : pos + 8]))
            pos += 8
        elif wire == 5:
            out.append((field, wire, buf[pos : pos + 4]))
            pos += 4
        else:
            raise ValueError(f"Unsupported protobuf wire type: {wire}")
    if pos != n:
        raise ValueError("Truncated protobuf stream")
    return out


def parse_onnx_and_eval(onnx_bytes: bytes, obs: NDArray[np.float64]) -> dict[str, Any]:
    """Decode exported ONNX protobuf, verify graph metadata, and execute float32 forward pass."""
    m_fields = _iter_fields(onnx_bytes)
    ir_version = next(v for f, w, v in m_fields if f == 1 and w == 0)
    producer = next(v.decode("utf-8") for f, w, v in m_fields if f == 2 and w == 2)
    opset_bytes = next(v for f, w, v in m_fields if f == 8 and w == 2)
    opset_ver = next(v for f, w, v in _iter_fields(opset_bytes) if f == 2 and w == 0)
    graph_bytes = next(v for f, w, v in m_fields if f == 7 and w == 2)

    g_fields = _iter_fields(graph_bytes)
    nodes = [v for f, w, v in g_fields if f == 1 and w == 2]
    inits = [v for f, w, v in g_fields if f == 5 and w == 2]

    op_seq: list[str] = []
    for n_bytes in nodes:
        nf = _iter_fields(n_bytes)
        op_seq.append(next(v.decode("utf-8") for f, w, v in nf if f == 4 and w == 2))

    tensors: dict[str, NDArray[np.float32]] = {}
    for t_bytes in inits:
        tf = _iter_fields(t_bytes)
        dims = tuple(int(v) for f, w, v in tf if f == 1 and w == 0)
        dtype = next(v for f, w, v in tf if f == 2 and w == 0)
        if dtype != 1:
            raise ValueError(f"Expected FLOAT tensor (1), got {dtype}")
        name = next(v.decode("utf-8") for f, w, v in tf if f == 8 and w == 2)
        raw = next(v for f, w, v in tf if f == 9 and w == 2)
        expected_nbytes = int(np.prod(dims)) * 4
        if len(raw) != expected_nbytes:
            raise ValueError(f"Tensor {name} size mismatch: {len(raw)} vs {expected_nbytes}")
        arr = np.frombuffer(raw, dtype="<f4").reshape(dims).copy()
        tensors[name] = arr

    x = np.asarray(obs, dtype=np.float32)
    h1 = np.maximum(np.float32(0.0), x @ tensors["w1"].T + tensors["b1"])
    h2 = np.maximum(np.float32(0.0), h1 @ tensors["w2"].T + tensors["b2"])
    y = np.tanh(h2 @ tensors["w_mean"].T + tensors["b_mean"])
    return {
        "ir_version": int(ir_version),
        "opset_version": int(opset_ver),
        "producer_name": producer,
        "op_sequence": op_seq,
        "tensor_shapes": {k: list(v.shape) for k, v in tensors.items()},
        "action_norm": y,
    }


def export_deploy_artifacts(
    ckpt_dir: Path = DEFAULT_CKPT_DIR,
    out_dir: Path = DEFAULT_OUT_DIR,
) -> dict[str, Any]:
    """Export sealed A10 seed_90001 actor to pure .npz, ONNX IR v8, and manifest JSON."""
    out_dir.mkdir(parents=True, exist_ok=True)
    src_npz = ckpt_dir / "policy_weights.npz"
    src_meta_p = ckpt_dir / "policy_meta.json"
    src_meta = json.loads(src_meta_p.read_text(encoding="utf-8"))
    with np.load(src_npz) as data:
        weights = {k: np.ascontiguousarray(data[k], dtype=np.float64) for k in WEIGHT_KEYS}

    w_sha = weights_digest(weights)
    src_npz_sha = sha256_file(src_npz)
    sealed_manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    sealed_pol = sealed_manifest["candidates"]["A10_ccr_v3"]["policies"][0]
    if w_sha != sealed_pol["weights_sha256"]:
        raise RuntimeError(f"weights SHA-256 mismatch vs P10_SEALED_MANIFEST: {w_sha}")

    out_npz = out_dir / "a10_seed90001_actor.npz"
    np.savez(
        out_npz,
        w1=weights["w1"],
        b1=weights["b1"],
        w2=weights["w2"],
        b2=weights["b2"],
        w_mean=weights["w_mean"],
        b_mean=weights["b_mean"],
        action_scale_nm=np.array([float(src_meta.get("action_scale_nm", 0.06))], dtype=np.float64),
    )
    out_onnx = out_dir / "a10_seed90001_actor.onnx"
    onnx_bytes = encode_mlp_onnx(weights)
    out_onnx.write_bytes(onnx_bytes)

    # Immediate structural + float32 parity self-check
    probe_obs = np.linspace(-0.5, 0.5, weights["w1"].shape[1], dtype=np.float64)
    decoded = parse_onnx_and_eval(onnx_bytes, probe_obs)
    h1 = np.maximum(
        0.0,
        probe_obs.astype(np.float32) @ weights["w1"].astype(np.float32).T
        + weights["b1"].astype(np.float32),
    )
    h2 = np.maximum(0.0, h1 @ weights["w2"].astype(np.float32).T + weights["b2"].astype(np.float32))
    ref_y = np.tanh(
        h2 @ weights["w_mean"].astype(np.float32).T + weights["b_mean"].astype(np.float32)
    )
    parity_max_diff = float(np.max(np.abs(decoded["action_norm"] - ref_y)))
    if parity_max_diff > 1e-6:
        raise RuntimeError(f"ONNX export parity check failed: max diff {parity_max_diff}")

    info = {
        "schema_version": "1.0.0",
        "source_arm": "A10_ccr_v3 (A10a_clean_obs)",
        "source_seed": 90001,
        "source_hp_id": str(src_meta.get("hp_id", "hp4_low_entropy_utd")),
        "source_npz_rel": _rel_or_posix(src_npz),
        "source_npz_sha256": src_npz_sha,
        "weights_sha256": w_sha,
        "external_pt_path": sealed_pol["external_pt_path"],
        "external_pt_sha256": sealed_pol["pt_file_sha256"],
        "exported_npz": _rel_or_posix(out_npz),
        "exported_npz_sha256": sha256_file(out_npz),
        "exported_onnx": _rel_or_posix(out_onnx),
        "exported_onnx_sha256": sha256_file(out_onnx),
        "onnx_ir_version": int(decoded["ir_version"]),
        "onnx_opset_version": int(decoded["opset_version"]),
        "onnx_ops": decoded["op_sequence"],
        "onnx_float32_selfcheck_max_abs_diff": parity_max_diff,
        "obs_dim": int(weights["w1"].shape[1]),
        "action_dim": int(weights["w_mean"].shape[0]),
        "action_scale_nm": float(src_meta.get("action_scale_nm", 0.06)),
    }
    manifest_out = out_dir / "manifest.json"
    manifest_out.write_text(json.dumps(info, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return info


__all__ = [
    "DEFAULT_CKPT_DIR",
    "DEFAULT_OUT_DIR",
    "encode_mlp_onnx",
    "export_deploy_artifacts",
    "parse_onnx_and_eval",
    "sha256_file",
    "weights_digest",
]
