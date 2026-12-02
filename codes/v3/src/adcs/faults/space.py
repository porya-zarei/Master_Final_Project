"""Parameterized fault space, disjoint region splits, and cryptographic test-lock (V3-P4).

Fixes W1 (test-set reuse/leakage) and W15 (hand-picked sparse scenarios) by:
1. Representing faults over a continuous 18-dimensional unit hypercube u in [0, 1]^18 paired
   with discrete strata (`nominal`, `bias_stiction`, `partial_eff`, `combined`, `mismatch`,
   `hard_infeas_probe`, `mixed`).
2. Partitioning fault-manifold severity, wheel index, timing, and mismatch parameters across
   disjoint region bounds (`train`/`test_ID`, `val`, `test_OOD`, `stress`, `test_reserve`)
   paired with strictly disjoint seed blocks (`100..109` permanently quarantined).
3. Enforcing AGENT_MISSION.md §6.1 cryptographic test-lock on locked regions until
   `v3-protocol-freeze` tag, sealed manifest SHA-256 hashes, clean git tree, and
   one-shot `TEST_UNLOCK.json` + `TEST_ACCESS_LOG.md` checks all pass.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import numpy as np
from scipy.stats.qmc import LatinHypercube, Sobol

from adcs.faults.catalog import FaultEvent, ScenarioSpec
from adcs.utils.seeding import sha256_canonical

if TYPE_CHECKING:
    from adcs.evaluation.feasibility import PhysicalFeasibilityOracle

RegionName = Literal["train", "val", "test_ID", "test_OOD", "stress", "test_reserve"]
StratumName = Literal[
    "nominal",
    "bias_stiction",
    "partial_eff",
    "combined",
    "mismatch",
    "hard_infeas_probe",
    "mixed",
]
ConcreteStratumName = Literal[
    "nominal",
    "bias_stiction",
    "partial_eff",
    "combined",
    "mismatch",
    "hard_infeas_probe",
]
SamplingMethod = Literal["random", "sobol", "lhs"]
DurationMode = Literal["persistent", "windowed", "intermittent"]

UNIT_DIM = 18
QUARANTINED_SEEDS: frozenset[int] = frozenset(range(100, 110))
DEV_AUDIT_SEED_RANGE: tuple[int, int] = (200, 999)
LOCKED_REGIONS: frozenset[RegionName] = frozenset(
    {"test_ID", "test_OOD", "stress", "test_reserve"}
)
SEED_RANGES: dict[RegionName, tuple[int, int]] = {
    "train": (1000, 4999),
    "val": (5000, 9999),
    "test_ID": (10_000, 19_999),
    "test_OOD": (20_000, 29_999),
    "stress": (30_000, 39_999),
    "test_reserve": (40_000, 49_999),
}

CONCRETE_STRATA: tuple[ConcreteStratumName, ...] = (
    "nominal",
    "bias_stiction",
    "partial_eff",
    "combined",
    "mismatch",
    "hard_infeas_probe",
)

# Cumulative probability cutoffs for `stratum == "mixed"` (via u[0]):
# 15% nominal, 20% bias_stiction, 20% partial_eff, 20% combined, 15% mismatch, 10% hard_infeas_probe
_MIXED_CUTOFFS: tuple[tuple[float, ConcreteStratumName], ...] = (
    (0.15, "nominal"),
    (0.35, "bias_stiction"),
    (0.55, "partial_eff"),
    (0.75, "combined"),
    (0.90, "mismatch"),
    (1.01, "hard_infeas_probe"),
)

_DEFAULT_FREEZE_TAG = "v3-protocol-freeze"
_DEFAULT_EPISODE_DURATION_S = 160.0


class TestLockError(PermissionError):
    """Raised when locked test/stress/reserve fault regions are accessed improperly."""

    __test__ = False


@dataclass(frozen=True)
class RegionSpec:
    """Disjoint parameter bounds characterizing one fault-space region."""

    name: str
    rw_eff_brackets: tuple[tuple[float, float], ...]
    rw_bias_mag_range_nm: tuple[float, float]
    rw_coulomb_range_nm: tuple[float, float]
    primary_wheel_indices: tuple[int, ...]
    onset_range_s: tuple[float, float]
    ramp_range_s: tuple[float, float]
    st_dropout_dur_range_s: tuple[float, float]
    inertia_dev_range: tuple[float, float]
    rw_lag_scale_range: tuple[float, float]
    init_att_deg_range: tuple[float, float]
    init_rate_rad_s_range: tuple[float, float]
    init_h_mag_range_nms: tuple[float, float]
    mtq_eff_range: tuple[float, float]
    combined_fault_count: int


_IN_DIST_SPEC = RegionSpec(
    name="in_distribution",
    rw_eff_brackets=((0.35, 0.85),),
    rw_bias_mag_range_nm=(0.005, 0.025),
    rw_coulomb_range_nm=(0.003, 0.012),
    primary_wheel_indices=(0, 1),
    onset_range_s=(10.0, 35.0),
    ramp_range_s=(5.0, 15.0),
    st_dropout_dur_range_s=(10.0, 25.0),
    inertia_dev_range=(0.05, 0.16),
    rw_lag_scale_range=(0.85, 1.40),
    init_att_deg_range=(10.0, 30.0),
    init_rate_rad_s_range=(0.008, 0.018),
    init_h_mag_range_nms=(0.0, 2.8),
    mtq_eff_range=(0.50, 1.00),
    combined_fault_count=2,
)

_VAL_SPEC = RegionSpec(
    name="val",
    rw_eff_brackets=((0.28, 0.35), (0.85, 0.92)),
    rw_bias_mag_range_nm=(0.025, 0.030),
    rw_coulomb_range_nm=(0.012, 0.015),
    primary_wheel_indices=(0, 1, 2),
    onset_range_s=(35.0, 45.0),
    ramp_range_s=(15.0, 22.0),
    st_dropout_dur_range_s=(25.0, 32.0),
    inertia_dev_range=(0.16, 0.20),
    rw_lag_scale_range=(1.40, 1.75),
    init_att_deg_range=(30.0, 36.0),
    init_rate_rad_s_range=(0.018, 0.022),
    init_h_mag_range_nms=(2.8, 3.6),
    mtq_eff_range=(0.40, 0.50),
    combined_fault_count=2,
)

_OOD_SPEC = RegionSpec(
    name="test_OOD",
    rw_eff_brackets=((0.18, 0.28),),
    rw_bias_mag_range_nm=(0.030, 0.036),
    rw_coulomb_range_nm=(0.015, 0.018),
    primary_wheel_indices=(2,),  # Held-out primary wheel index for single-wheel OOD strata
    onset_range_s=(45.0, 55.0),
    ramp_range_s=(22.0, 27.0),
    st_dropout_dur_range_s=(32.0, 42.0),
    inertia_dev_range=(0.20, 0.26),
    rw_lag_scale_range=(1.75, 2.15),
    init_att_deg_range=(36.0, 48.0),
    init_rate_rad_s_range=(0.022, 0.026),
    init_h_mag_range_nms=(3.6, 4.4),
    mtq_eff_range=(0.25, 0.40),
    combined_fault_count=3,
)

_STRESS_SPEC = RegionSpec(
    name="stress",
    rw_eff_brackets=((0.10, 0.18),),
    rw_bias_mag_range_nm=(0.036, 0.040),
    rw_coulomb_range_nm=(0.018, 0.020),
    primary_wheel_indices=(0, 1, 2),
    onset_range_s=(55.0, 60.0),
    ramp_range_s=(27.0, 30.0),
    st_dropout_dur_range_s=(42.0, 60.0),
    inertia_dev_range=(0.26, 0.30),
    rw_lag_scale_range=(2.15, 2.50),
    init_att_deg_range=(48.0, 60.0),
    init_rate_rad_s_range=(0.026, 0.030),
    init_h_mag_range_nms=(4.4, 5.1),
    mtq_eff_range=(0.15, 0.25),
    combined_fault_count=3,
)

REGION_SPECS: dict[RegionName, RegionSpec] = {
    "train": RegionSpec(**{**_IN_DIST_SPEC.__dict__, "name": "train"}),
    "val": _VAL_SPEC,
    "test_ID": RegionSpec(**{**_IN_DIST_SPEC.__dict__, "name": "test_ID"}),
    "test_OOD": _OOD_SPEC,
    "stress": _STRESS_SPEC,
    "test_reserve": RegionSpec(**{**_OOD_SPEC.__dict__, "name": "test_reserve"}),
}


def _lerp(lo: float, hi: float, u: float) -> float:
    return float(lo + np.clip(u, 0.0, 1.0) * (hi - lo))


def _sample_brackets(brackets: tuple[tuple[float, float], ...], u: float) -> float:
    lengths = np.array([hi - lo for lo, hi in brackets], dtype=np.float64)
    total = float(np.sum(lengths))
    pos = float(np.clip(u, 0.0, 1.0)) * total
    acc = 0.0
    for (lo, hi), length in zip(brackets, lengths, strict=True):
        if pos <= acc + length or hi == brackets[-1][1]:
            frac = (pos - acc) / max(float(length), 1e-12)
            return float(lo + np.clip(frac, 0.0, 1.0) * (hi - lo))
        acc += float(length)
    return float(brackets[-1][1])


def _pick_tuple_item(items: tuple[int, ...], u: float) -> int:
    idx = min(len(items) - 1, int(np.clip(u, 0.0, 0.999999999) * len(items)))
    return int(items[idx])


@dataclass(frozen=True)
class FaultSample:
    """Deterministic, hash-identified parameterized sample from `FaultSpace`."""

    fault_sample_id: str
    region: RegionName
    stratum: ConcreteStratumName
    sample_seed: int
    unit_vector: tuple[float, ...]
    duration_s: float
    initial_attitude_err_deg: float
    initial_rate_err_rad_s: float
    initial_wheel_momentum_nms: tuple[float, float, float]
    inertia_scale_xyz: tuple[float, float, float]
    residual_dipole_am2: tuple[float, float, float]
    rw_time_constant_scale: float
    events: tuple[FaultEvent, ...]
    fault_count: int
    duration_mode: DurationMode
    has_transition: bool
    metadata: dict[str, Any]

    def to_scenario_spec(self) -> ScenarioSpec:
        """Convert this sample to an immutable `ScenarioSpec` for oracle or episode runner."""
        return ScenarioSpec(
            scenario_id=self.fault_sample_id,
            category=self.stratum,
            split=self.region,
            description=(
                f"FaultSpace({self.region}/{self.stratum}, seed={self.sample_seed}, "
                f"mode={self.duration_mode}, k={self.fault_count})"
            ),
            duration_s=self.duration_s,
            initial_attitude_err_deg=self.initial_attitude_err_deg,
            initial_rate_err_rad_s=self.initial_rate_err_rad_s,
            initial_wheel_momentum_nms=self.initial_wheel_momentum_nms,
            inertia_scale_xyz=self.inertia_scale_xyz,
            residual_dipole_am2=self.residual_dipole_am2,
            rw_time_constant_scale=self.rw_time_constant_scale,
            events=self.events,
        )


def _resolve_stratum(stratum: StratumName, u0: float) -> ConcreteStratumName:
    if stratum != "mixed":
        return stratum
    for cutoff, target in _MIXED_CUTOFFS:
        if u0 < cutoff:
            return target
    return "hard_infeas_probe"


def _make_window_events(
    fault_type: str,
    *,
    onset_s: float,
    ramp_s: float,
    target_index: int,
    severity: float,
    mode: DurationMode,
    u_dur: float,
    extra: dict[str, Any] | None = None,
) -> tuple[FaultEvent, ...]:
    ext = {} if extra is None else dict(extra)
    if mode == "persistent":
        return (
            FaultEvent(
                fault_type=fault_type,
                start_s=onset_s,
                end_s=None,
                ramp_s=ramp_s,
                target_index=target_index,
                severity=severity,
                extra=ext,
            ),
        )
    if mode == "windowed":
        dur = _lerp(20.0, 45.0, u_dur)
        return (
            FaultEvent(
                fault_type=fault_type,
                start_s=onset_s,
                end_s=min(150.0, onset_s + dur),
                ramp_s=min(ramp_s, 0.5 * dur),
                target_index=target_index,
                severity=severity,
                extra=ext,
            ),
        )
    # intermittent: two distinct active bursts
    b1 = _lerp(15.0, 25.0, u_dur)
    gap = 15.0
    t2 = min(135.0, onset_s + b1 + gap)
    return (
        FaultEvent(
            fault_type=fault_type,
            start_s=onset_s,
            end_s=onset_s + b1,
            ramp_s=min(ramp_s, 0.5 * b1),
            target_index=target_index,
            severity=severity,
            extra=ext,
        ),
        FaultEvent(
            fault_type=fault_type,
            start_s=t2,
            end_s=min(155.0, t2 + b1),
            ramp_s=min(ramp_s, 0.5 * b1),
            target_index=target_index,
            severity=severity,
            extra=ext,
        ),
    )


def decode_unit_vector(
    unit_vector: np.ndarray | tuple[float, ...],
    *,
    region: RegionName,
    stratum: StratumName,
    sample_seed: int,
    duration_s: float = _DEFAULT_EPISODE_DURATION_S,
) -> FaultSample:
    """Deterministically map `u in [0, 1]^18` and `(region, stratum)` to a `FaultSample`."""
    u = np.asarray(unit_vector, dtype=np.float64)
    if u.shape != (UNIT_DIM,) or not np.all(np.isfinite(u)):
        raise ValueError(f"unit_vector must have finite shape ({UNIT_DIM},), got {u.shape}")
    u = np.clip(u, 0.0, 1.0)

    if region == "test_reserve":
        spec = _IN_DIST_SPEC if (sample_seed % 2 == 0) else _OOD_SPEC
    else:
        spec = REGION_SPECS[region]

    resolved_stratum = _resolve_stratum(stratum, float(u[0]))

    init_att_deg = _lerp(*spec.init_att_deg_range, float(u[1]))
    init_rate = _lerp(*spec.init_rate_rad_s_range, float(u[2]))
    h_mag = _lerp(*spec.init_h_mag_range_nms, float(u[3]))
    # Distribute initial momentum across wheels preserving ||h_init||_inf within spec bracket
    h_signs = (
        1.0 if u[4] >= 0.5 else -1.0,
        1.0 if u[5] >= 0.5 else -1.0,
        1.0 if u[6] >= 0.5 else -1.0,
    )
    h_scale_2 = _lerp(0.2, 0.85, float(u[4]))
    h_scale_3 = _lerp(0.2, 0.85, float(u[5]))
    dom_ax = min(2, int(u[6] * 3.0))
    h_arr = [
        h_mag * h_scale_2 * h_signs[0],
        h_mag * h_scale_3 * h_signs[1],
        h_mag * 0.5 * h_signs[2],
    ]
    h_arr[dom_ax] = h_mag * h_signs[dom_ax]
    init_h: tuple[float, float, float] = (float(h_arr[0]), float(h_arr[1]), float(h_arr[2]))

    onset_s = _lerp(*spec.onset_range_s, float(u[7]))
    ramp_s = 0.0 if u[8] < 0.5 else _lerp(*spec.ramp_range_s, (float(u[8]) - 0.5) * 2.0)
    if u[9] < 0.65:
        dur_mode: DurationMode = "persistent"
    elif u[9] < 0.85:
        dur_mode = "windowed"
    else:
        dur_mode = "intermittent"

    wheel_idx = _pick_tuple_item(spec.primary_wheel_indices, float(u[10]))
    events: list[FaultEvent] = []
    inertia_scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    residual_dipole: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rw_lag_scale = 1.0
    has_transition = False
    meta: dict[str, Any] = {
        "rw_eff": 1.0,
        "rw_bias_nm": 0.0,
        "rw_coulomb_nm": 0.0,
        "inertia_dev": 0.0,
        "mtq_eff": 1.0,
        "probe_family": None,
    }

    if resolved_stratum == "nominal":
        fault_count = 0

    elif resolved_stratum == "bias_stiction":
        bias_mag = _lerp(*spec.rw_bias_mag_range_nm, float(u[11]))
        bias_sign = 1.0 if u[12] >= 0.5 else -1.0
        bias_val = bias_sign * bias_mag
        coulomb = _lerp(*spec.rw_coulomb_range_nm, float(u[13]))
        stiction = 0.4 * coulomb
        viscous = min(8.0e-5, 3.0e-3 * coulomb)
        events.extend(
            _make_window_events(
                "rw_torque_bias",
                onset_s=onset_s,
                ramp_s=ramp_s,
                target_index=wheel_idx,
                severity=bias_val,
                mode=dur_mode,
                u_dur=float(u[14]),
            )
        )
        events.extend(
            _make_window_events(
                "rw_friction",
                onset_s=onset_s,
                ramp_s=ramp_s,
                target_index=wheel_idx,
                severity=coulomb,
                mode=dur_mode,
                u_dur=float(u[14]),
                extra={"viscous": viscous, "stiction": stiction},
            )
        )
        fault_count = 1
        meta["rw_bias_nm"] = abs(bias_val)
        meta["rw_coulomb_nm"] = coulomb

    elif resolved_stratum == "partial_eff":
        eff = _sample_brackets(spec.rw_eff_brackets, float(u[11]))
        events.extend(
            _make_window_events(
                "rw_effectiveness_loss",
                onset_s=onset_s,
                ramp_s=ramp_s,
                target_index=wheel_idx,
                severity=eff,
                mode=dur_mode,
                u_dur=float(u[14]),
            )
        )
        fault_count = 1
        meta["rw_eff"] = eff

    elif resolved_stratum == "mismatch":
        dev = _lerp(*spec.inertia_dev_range, float(u[11]))
        s0 = 1.0 + dev * (1.0 if u[12] >= 0.5 else -1.0)
        s1 = 1.0 + dev * (1.0 if u[13] >= 0.5 else -1.0)
        s2 = 1.0 - dev * (1.0 if u[14] >= 0.5 else -1.0)
        inertia_scale = (float(s0), float(s1), float(s2))
        residual_dipole = (
            _lerp(-0.10, 0.10, float(u[15])),
            _lerp(-0.10, 0.10, float(u[16])),
            _lerp(-0.08, 0.08, float(u[17])),
        )
        rw_lag_scale = _lerp(*spec.rw_lag_scale_range, float(u[12]))
        mtq_eff = _lerp(*spec.mtq_eff_range, float(u[13]))
        events.append(
            FaultEvent(
                "mtq_effectiveness_loss",
                start_s=onset_s,
                ramp_s=ramp_s,
                target_index=min(2, int(u[10] * 3.0)),
                severity=mtq_eff,
            )
        )
        fault_count = 1
        meta["inertia_dev"] = dev
        meta["mtq_eff"] = mtq_eff

    elif resolved_stratum == "combined":
        # Place actuator degradation and torque bias on DISTINCT wheels so combined faults
        # challenge coordination & estimation while remaining physically controllable.
        w_perm = ((0, 1, 2), (1, 2, 0), (2, 0, 1), (0, 2, 1), (1, 0, 2), (2, 1, 0))[
            min(5, int(u[10] * 6.0))
        ]
        eff = _sample_brackets(spec.rw_eff_brackets, float(u[11]))
        bias_mag = _lerp(*spec.rw_bias_mag_range_nm, float(u[12]))
        bias_val = bias_mag * (1.0 if u[13] >= 0.5 else -1.0)
        events.append(
            FaultEvent(
                "rw_effectiveness_loss",
                start_s=onset_s,
                ramp_s=ramp_s,
                target_index=w_perm[0],
                severity=eff,
            )
        )
        t_second = min(60.0, onset_s + _lerp(5.0, 15.0, float(u[14])))
        has_transition = True
        events.append(
            FaultEvent(
                "rw_torque_bias",
                start_s=t_second,
                ramp_s=ramp_s,
                target_index=w_perm[1],
                severity=bias_val,
            )
        )
        st_dur = _lerp(*spec.st_dropout_dur_range_s, float(u[15]))
        st_start = min(58.0, onset_s + 5.0)
        events.append(
            FaultEvent(
                "star_tracker_dropout",
                start_s=st_start,
                end_s=min(115.0, st_start + st_dur),
                severity=1.0,
            )
        )
        if spec.combined_fault_count >= 3:
            coulomb = _lerp(*spec.rw_coulomb_range_nm, float(u[16]))
            events.append(
                FaultEvent(
                    "rw_friction",
                    start_s=onset_s,
                    ramp_s=ramp_s,
                    target_index=w_perm[2],
                    severity=coulomb,
                    extra={"stiction": 0.4 * coulomb, "viscous": min(8e-5, 3e-3 * coulomb)},
                )
            )
            meta["rw_coulomb_nm"] = coulomb
        dev = 0.5 * _lerp(*spec.inertia_dev_range, float(u[17]))
        inertia_scale = (1.0 + dev, 1.0 - dev, 1.0 + 0.5 * dev)
        rw_lag_scale = _lerp(*spec.rw_lag_scale_range, float(u[17]))
        fault_count = spec.combined_fault_count
        meta["rw_eff"] = eff
        meta["rw_bias_nm"] = abs(bias_val)
        meta["inertia_dev"] = dev

    else:  # "hard_infeas_probe": spans controllable/boundary/infeasible transition
        ax = min(2, int(u[10] * 3.0))
        fault_count = 1
        if u[11] < 0.40:
            # Same-wheel low effectiveness + bias near |bias| ≈ eff * 0.15 -> crosses boundary
            eff = _lerp(0.14, 0.34, float(u[12]))
            bias_mag = float(
                np.clip(eff * 0.15 + _lerp(-0.011, 0.011, float(u[13])), 0.008, 0.065)
            )
            bias_val = bias_mag * (1.0 if u[14] >= 0.5 else -1.0)
            events.append(
                FaultEvent(
                    "rw_effectiveness_loss",
                    start_s=onset_s,
                    ramp_s=0.0,
                    target_index=ax,
                    severity=eff,
                )
            )
            events.append(
                FaultEvent(
                    "rw_torque_bias",
                    start_s=onset_s,
                    ramp_s=0.0,
                    target_index=ax,
                    severity=bias_val,
                )
            )
            fault_count = 2
            meta["probe_family"] = "low_eff_same_wheel_bias"
            meta["rw_eff"] = eff
            meta["rw_bias_nm"] = abs(bias_val)
        elif u[11] < 0.75:
            # Initial wheel momentum + aligned external disturbance crossing h_max=6.0 wall
            h_probe = _lerp(4.2, 5.6, float(u[12]))
            init_h_mut = [0.0, 0.0, 0.0]
            init_h_mut[ax] = h_probe
            init_h = (init_h_mut[0], init_h_mut[1], init_h_mut[2])
            rem_time = max(40.0, duration_s - onset_s)
            d_crit = max(0.002, (6.0 - h_probe - 0.22) / rem_time)
            d_val = float(np.clip(d_crit + _lerp(-0.0045, 0.0075, float(u[13])), 0.001, 0.025))
            d_vec = [0.0, 0.0, 0.0]
            d_vec[ax] = d_val
            events.append(
                FaultEvent(
                    "disturbance_torque",
                    start_s=onset_s,
                    severity=d_val,
                    extra={"torque_nm": d_vec},
                )
            )
            meta["probe_family"] = "momentum_wall_crossing"
        elif u[11] < 0.90:
            stq = _lerp(0.005, 0.05, float(u[12])) * (1.0 if u[13] >= 0.5 else -1.0)
            events.append(
                FaultEvent("rw_stuck_torque", start_s=onset_s, target_index=ax, severity=stq)
            )
            meta["probe_family"] = "stuck_torque"
        else:
            end_s = None if u[12] >= 0.25 else min(onset_s + _lerp(6.0, 12.0, float(u[13])), 100.0)
            events.append(
                FaultEvent("rw_lock", start_s=onset_s, end_s=end_s, target_index=ax, severity=0.0)
            )
            meta["probe_family"] = "rw_lock"

    canonical_payload = {
        "region": region,
        "stratum": resolved_stratum,
        "sample_seed": sample_seed,
        "u": [round(float(x), 12) for x in u.tolist()],
        "duration_s": duration_s,
    }
    digest12 = sha256_canonical(canonical_payload)[:12]
    sample_id = f"{region}_{resolved_stratum}_{digest12}"

    return FaultSample(
        fault_sample_id=sample_id,
        region=region,
        stratum=resolved_stratum,
        sample_seed=sample_seed,
        unit_vector=tuple(float(x) for x in u.tolist()),
        duration_s=float(duration_s),
        initial_attitude_err_deg=init_att_deg,
        initial_rate_err_rad_s=init_rate,
        initial_wheel_momentum_nms=init_h,
        inertia_scale_xyz=inertia_scale,
        residual_dipole_am2=residual_dipole,
        rw_time_constant_scale=float(rw_lag_scale),
        events=tuple(events),
        fault_count=fault_count,
        duration_mode=dur_mode,
        has_transition=has_transition,
        metadata=meta,
    )


class TestLockGuard:
    """Enforces AGENT_MISSION.md §6.1 cryptographic test-lock & one-shot access logging."""

    __test__ = False

    def __init__(
        self,
        repo_root: Path | None = None,
        *,
        unlock_path: Path | None = None,
        access_log_path: Path | None = None,
        freeze_tag: str = _DEFAULT_FREEZE_TAG,
    ) -> None:
        self.repo_root = (
            Path(__file__).resolve().parents[5] if repo_root is None else Path(repo_root)
        )
        self.unlock_path = (
            self.repo_root / "docs" / "research" / "TEST_UNLOCK.json"
            if unlock_path is None
            else Path(unlock_path)
        )
        self.access_log_path = (
            self.repo_root / "docs" / "research" / "TEST_ACCESS_LOG.md"
            if access_log_path is None
            else Path(access_log_path)
        )
        self.freeze_tag = freeze_tag

    def _run_git(self, args: list[str]) -> str:
        proc = subprocess.run(
            ["git", "-C", str(self.repo_root), *args],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise TestLockError(
                f"Git command {args!r} failed in {self.repo_root}: {proc.stderr.strip()}"
            )
        return proc.stdout.rstrip("\r\n")

    def _check_clean_working_tree(self) -> None:
        status = self._run_git(["status", "--porcelain"])
        if not status.strip():
            return
        allowed_rels = set()
        for p in (self.unlock_path, self.access_log_path):
            try:
                allowed_rels.add(p.resolve().relative_to(self.repo_root.resolve()).as_posix())
            except ValueError:
                pass
        dirty_others: list[str] = []
        for raw_line in status.splitlines():
            if len(raw_line) < 4:
                continue
            rel = raw_line[3:].strip().strip('"')
            if rel not in allowed_rels:
                dirty_others.append(raw_line)
        if dirty_others:
            raise TestLockError(
                f"Test-lock requires clean working tree (dirty files: {dirty_others[:5]})."
            )

    def _read_access_records(self) -> list[dict[str, str]]:
        if not self.access_log_path.exists():
            return []
        records: list[dict[str, str]] = []
        for line in self.access_log_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped.startswith("|"):
                continue
            cols = [c.strip().strip("`") for c in stripped.strip("|").split("|")]
            if len(cols) < 8 or cols[0] == "timestamp_utc" or set(cols[0]) <= {"-", ":"}:
                continue
            unlock_sha = cols[7]
            unlock_id = cols[8] if len(cols) >= 9 and cols[8] else unlock_sha[:16]
            event_type = (cols[9] if len(cols) >= 10 and cols[9] else "ACCESS").upper()
            session_id = cols[10] if len(cols) >= 11 and cols[10] else unlock_id
            records.append(
                {
                    "timestamp_utc": cols[0],
                    "region": cols[1],
                    "candidate_set_id": cols[2],
                    "git_commit": cols[3],
                    "tag_commit": cols[4],
                    "n_samples": cols[5],
                    "seed": cols[6],
                    "unlock_sha256": unlock_sha,
                    "unlock_id": unlock_id,
                    "event_type": event_type,
                    "session_id": session_id,
                }
            )
        return records

    def _read_logged_pairs(self) -> set[tuple[str, str]]:
        return {
            (rec["candidate_set_id"], rec["region"])
            for rec in self._read_access_records()
            if rec["event_type"] == "ACCESS"
        }

    def _append_access_log(
        self,
        *,
        region: str,
        candidate_set_id: str,
        git_commit: str,
        tag_commit: str,
        n_samples: int,
        seed: int,
        unlock_sha256: str,
        unlock_id: str,
        event_type: Literal["ACCESS", "RESUME", "COMPLETE"] = "ACCESS",
        session_id: str = "",
    ) -> None:
        if not self.access_log_path.exists():
            self.access_log_path.parent.mkdir(parents=True, exist_ok=True)
            self.access_log_path.write_text(
                "# TEST_ACCESS_LOG.md — Confirmatory Test-Region Access Log\n\n"
                "| timestamp_utc | region | candidate_set_id | git_commit | tag_commit | "
                "n_samples | seed | unlock_sha256 | unlock_id | event_type | session_id |\n"
                "|---|---|---|---|---|---:|---:|---|---|---|---|\n",
                encoding="utf-8",
            )
        ts = datetime.now(UTC).isoformat()
        eff_session = session_id if session_id else unlock_id
        row = (
            f"| {ts} | `{region}` | `{candidate_set_id}` | `{git_commit[:12]}` | "
            f"`{tag_commit[:12]}` | {n_samples} | {seed} | `{unlock_sha256}` | "
            f"`{unlock_id}` | `{event_type}` | `{eff_session}` |\n"
        )
        with self.access_log_path.open("a", encoding="utf-8") as fh:
            fh.write(row)

    def _validate_unlock_preconditions(
        self, region: RegionName
    ) -> tuple[dict[str, Any], str, str, str, str]:
        if not self.unlock_path.exists():
            raise TestLockError(
                f"Region {region!r} is LOCKED until V3-P10 protocol freeze and "
                f"researcher-created {self.unlock_path}."
            )

        unlock_bytes = self.unlock_path.read_bytes()
        unlock_sha256 = hashlib.sha256(unlock_bytes).hexdigest()
        try:
            unlock = json.loads(unlock_bytes.decode("utf-8"))
        except Exception as exc:
            raise TestLockError(f"Invalid JSON in {self.unlock_path}: {exc}") from exc

        tag_name = str(unlock.get("freeze_tag", self.freeze_tag))
        if tag_name != self.freeze_tag:
            raise TestLockError(
                f"TEST_UNLOCK freeze_tag {tag_name!r} != required {self.freeze_tag!r}."
            )
        tag_commit = self._run_git(
            ["rev-parse", "--verify", f"refs/tags/{self.freeze_tag}^{{commit}}"]
        ).strip()
        head_commit = self._run_git(["rev-parse", "HEAD"]).strip()
        self._check_clean_working_tree()

        allowed_regions = unlock.get("allowed_regions", [])
        if region not in allowed_regions:
            raise TestLockError(f"Region {region!r} not authorized in TEST_UNLOCK.json.")
        if region == "test_reserve" and not str(unlock.get("reserve_amendment_id", "")).strip():
            raise TestLockError("Accessing 'test_reserve' requires non-empty reserve_amendment_id.")

        candidate_set_id = str(unlock.get("candidate_set_id", "")).strip()
        candidates = unlock.get("candidates", {})
        if not candidate_set_id or not isinstance(candidates, dict) or len(candidates) == 0:
            raise TestLockError(
                "TEST_UNLOCK.json must register non-empty candidate_set_id & candidates."
            )

        manifest_hashes = unlock.get("freeze_manifest_hashes", {})
        if not isinstance(manifest_hashes, dict) or len(manifest_hashes) == 0:
            raise TestLockError("TEST_UNLOCK.json must include non-empty freeze_manifest_hashes.")
        for rel_path, expected_sha in manifest_hashes.items():
            fpath = self.repo_root / str(rel_path)
            if not fpath.exists():
                raise TestLockError(f"Sealed manifest file missing: {fpath}")
            actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
            if actual_sha.lower() != str(expected_sha).lower():
                raise TestLockError(
                    f"Sealed manifest SHA-256 mismatch for {rel_path}: "
                    f"expected {expected_sha}, got {actual_sha}."
                )

        unlock_id = str(unlock.get("unlock_id") or unlock_sha256[:16]).strip()
        return dict(unlock), unlock_sha256, unlock_id, head_commit, tag_commit

    def verify_and_log(
        self,
        region: RegionName,
        *,
        n_samples: int,
        seed: int,
        session_id: str | None = None,
        resume: bool = False,
    ) -> dict[str, Any]:
        """Verify all §6.1 lock preconditions for `region` and append access or resume log."""
        if region not in LOCKED_REGIONS:
            return {}

        unlock, unlock_sha256, unlock_id, head_commit, tag_commit = (
            self._validate_unlock_preconditions(region)
        )
        candidate_set_id = str(unlock["candidate_set_id"]).strip()
        raw_sess = "" if session_id is None else str(session_id).strip()
        eff_session_id = raw_sess if raw_sess else unlock_id

        prior = [
            rec
            for rec in self._read_access_records()
            if rec["candidate_set_id"] == candidate_set_id and rec["region"] == region
        ]
        if any(rec["event_type"] == "COMPLETE" for rec in prior):
            raise TestLockError(
                f"One-shot test lock finalized: ({candidate_set_id!r}, {region!r}) "
                f"already logged COMPLETE."
            )

        prior_access = [rec for rec in prior if rec["event_type"] == "ACCESS"]
        if not prior_access:
            if resume:
                raise TestLockError(
                    f"Cannot resume ({candidate_set_id!r}, {region!r}): no prior ACCESS recorded."
                )
            self._append_access_log(
                region=region,
                candidate_set_id=candidate_set_id,
                git_commit=head_commit,
                tag_commit=tag_commit,
                n_samples=n_samples,
                seed=seed,
                unlock_sha256=unlock_sha256,
                unlock_id=unlock_id,
                event_type="ACCESS",
                session_id=eff_session_id,
            )
            return unlock

        if not resume:
            raise TestLockError(
                f"One-shot test lock violated: ({candidate_set_id!r}, {region!r}) "
                f"has already accessed {region}."
            )

        orig = prior_access[0]
        if (
            orig["unlock_id"] != unlock_id
            or orig["unlock_sha256"].lower() != unlock_sha256.lower()
            or orig["session_id"] != eff_session_id
        ):
            raise TestLockError(
                f"Resume rejected for ({candidate_set_id!r}, {region!r}): "
                f"session/unlock identity mismatch (expected unlock_id={orig['unlock_id']!r}, "
                f"session_id={orig['session_id']!r}; got unlock_id={unlock_id!r}, "
                f"session_id={eff_session_id!r})."
            )

        self._append_access_log(
            region=region,
            candidate_set_id=candidate_set_id,
            git_commit=head_commit,
            tag_commit=tag_commit,
            n_samples=n_samples,
            seed=seed,
            unlock_sha256=unlock_sha256,
            unlock_id=unlock_id,
            event_type="RESUME",
            session_id=eff_session_id,
        )
        return unlock

    def mark_session_complete(
        self,
        region: RegionName,
        *,
        session_id: str | None = None,
    ) -> None:
        """Finalize an active one-shot test session so further access or resume is blocked."""
        if region not in LOCKED_REGIONS:
            return
        unlock, unlock_sha256, unlock_id, head_commit, tag_commit = (
            self._validate_unlock_preconditions(region)
        )
        candidate_set_id = str(unlock["candidate_set_id"]).strip()
        raw_sess = "" if session_id is None else str(session_id).strip()
        eff_session_id = raw_sess if raw_sess else unlock_id
        prior = [
            rec
            for rec in self._read_access_records()
            if rec["candidate_set_id"] == candidate_set_id and rec["region"] == region
        ]
        prior_access = [rec for rec in prior if rec["event_type"] == "ACCESS"]
        if not prior_access:
            raise TestLockError(
                f"Cannot mark COMPLETE for ({candidate_set_id!r}, {region!r}): no ACCESS found."
            )
        if any(rec["event_type"] == "COMPLETE" for rec in prior):
            raise TestLockError(
                f"({candidate_set_id!r}, {region!r}) is already marked COMPLETE."
            )
        orig = prior_access[0]
        if orig["unlock_id"] != unlock_id or orig["session_id"] != eff_session_id:
            raise TestLockError(
                f"COMPLETE rejected: session/unlock mismatch for ({candidate_set_id!r}, "
                f"{region!r})."
            )
        self._append_access_log(
            region=region,
            candidate_set_id=candidate_set_id,
            git_commit=head_commit,
            tag_commit=tag_commit,
            n_samples=0,
            seed=0,
            unlock_sha256=unlock_sha256,
            unlock_id=unlock_id,
            event_type="COMPLETE",
            session_id=eff_session_id,
        )


class FaultSpace:
    """Deterministic, region-split parameterized fault manifold with §6.1 test-lock."""

    def __init__(
        self,
        *,
        lock_guard: TestLockGuard | None = None,
        repo_root: Path | None = None,
    ) -> None:
        self.lock_guard = (
            TestLockGuard(repo_root=repo_root) if lock_guard is None else lock_guard
        )

    @staticmethod
    def validate_region_seed(region: RegionName, seed: int, n_samples: int = 1) -> None:
        if n_samples < 1:
            raise ValueError(f"n_samples must be >= 1, got {n_samples}")
        lo, hi = SEED_RANGES[region]
        end_seed = seed + n_samples - 1
        for s in (seed, end_seed):
            if s in QUARANTINED_SEEDS:
                raise ValueError(f"Seed {s} is in permanently quarantined E003 range (100..109).")
        if seed < lo or end_seed > hi:
            raise ValueError(
                f"Seeds [{seed}..{end_seed}] fall outside allocated range [{lo}..{hi}] "
                f"for region {region!r}."
            )

    @staticmethod
    def _generate_unit_matrix(n: int, *, seed: int, method: SamplingMethod) -> np.ndarray:
        rng = np.random.default_rng(seed)
        if method == "random":
            return rng.random((n, UNIT_DIM), dtype=np.float64)
        if method == "sobol":
            m = max(1, int(np.ceil(np.log2(max(2, n)))))
            sampler = Sobol(d=UNIT_DIM, scramble=True, rng=rng)
            return np.asarray(sampler.random_base2(m)[:n], dtype=np.float64)
        if method == "lhs":
            lhs = LatinHypercube(d=UNIT_DIM, rng=rng)
            return np.asarray(lhs.random(n), dtype=np.float64)
        raise ValueError(f"Unsupported sampling method: {method!r}")

    def sample(
        self,
        region: RegionName,
        n: int,
        *,
        seed: int,
        method: SamplingMethod = "random",
        stratum: StratumName = "mixed",
        duration_s: float = _DEFAULT_EPISODE_DURATION_S,
        session_id: str | None = None,
        resume: bool = False,
    ) -> list[FaultSample]:
        """Deterministically sample `n` fault scenarios from `region` (enforces test-lock)."""
        self.validate_region_seed(region, seed, n)
        self.lock_guard.verify_and_log(
            region,
            n_samples=n,
            seed=seed,
            session_id=session_id,
            resume=resume,
        )
        u_mat = self._generate_unit_matrix(n, seed=seed, method=method)
        return [
            decode_unit_vector(
                u_mat[i],
                region=region,
                stratum=stratum,
                sample_seed=seed + i,
                duration_s=duration_s,
            )
            for i in range(n)
        ]

    @staticmethod
    def audit_region_label_distribution(
        region: RegionName,
        oracle: PhysicalFeasibilityOracle,
        *,
        n_samples: int = 200,
        audit_seed: int = 500,
        method: SamplingMethod = "sobol",
        stratum: StratumName = "mixed",
        include_geometry: bool = False,
    ) -> dict[str, Any]:
        """Audit aggregate region oracle feasibility without unlocking confirmatory test seeds.

        Uses strictly dev audit seeds (200..999) and never returns FaultSample/ScenarioSpec objects.
        """
        dev_lo, dev_hi = DEV_AUDIT_SEED_RANGE
        end_s = audit_seed + n_samples - 1
        if audit_seed < dev_lo or end_s > dev_hi or any(
            s in QUARANTINED_SEEDS for s in range(audit_seed, end_s + 1)
        ):
            raise ValueError(
                f"audit_seed block [{audit_seed}..{end_s}] must lie inside dev range "
                f"[{dev_lo}..{dev_hi}] and avoid 100..109."
            )

        u_mat = FaultSpace._generate_unit_matrix(n_samples, seed=audit_seed, method=method)
        margins: list[float] = []
        labels: list[str] = []
        geom_rows: list[dict[str, Any]] = []
        for i in range(n_samples):
            fs = decode_unit_vector(
                u_mat[i], region=region, stratum=stratum, sample_seed=audit_seed + i
            )
            rep = oracle.evaluate(
                fs.to_scenario_spec(), seed=audit_seed + i, run_trajectory_opt=False
            )
            margins.append(float(rep.margin))
            labels.append(rep.label)
            if include_geometry:
                geom_rows.append(
                    {
                        "region": region,
                        "stratum": fs.stratum,
                        "oracle_label": rep.label,
                        "oracle_margin": float(rep.margin),
                        "rw_eff": float(fs.metadata["rw_eff"]),
                        "rw_bias_nm": float(fs.metadata["rw_bias_nm"]),
                        "onset_s": float(fs.events[0].start_s) if fs.events else 0.0,
                        "init_att_deg": float(fs.initial_attitude_err_deg),
                        "inertia_dev": float(fs.metadata["inertia_dev"]),
                        "rw_lag_scale": float(fs.rw_time_constant_scale),
                    }
                )

        n_ctrl = sum(1 for lbl in labels if lbl == "controllable")
        n_bnd = sum(1 for lbl in labels if lbl == "boundary")
        n_inf = sum(1 for lbl in labels if lbl == "infeasible")
        m_arr = np.asarray(margins, dtype=np.float64)
        out: dict[str, Any] = {
            "region": region,
            "stratum": stratum,
            "method": method,
            "n_total": n_samples,
            "n_controllable": n_ctrl,
            "n_boundary": n_bnd,
            "n_infeasible": n_inf,
            "pct_controllable": 100.0 * n_ctrl / n_samples,
            "pct_boundary": 100.0 * n_bnd / n_samples,
            "pct_infeasible": 100.0 * n_inf / n_samples,
            "margin_p10": float(np.percentile(m_arr, 10)),
            "margin_p50": float(np.percentile(m_arr, 50)),
            "margin_p90": float(np.percentile(m_arr, 90)),
        }
        if include_geometry:
            out["geometry"] = geom_rows
        return out
