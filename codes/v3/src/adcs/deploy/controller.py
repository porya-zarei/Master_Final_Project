"""Pure-NumPy standalone CCR v3 onboard controller for PIL/SIL deployment (Part C2 / C3).

Zero torch, scipy, or simulator dependencies. Encapsulates the complete deployed A10_ccr_v3
(or A7Z_zero_residual when `zero_residual=True`) onboard loop in exact execution order:
1. Reference resolution (provided LVLH quaternion/rate or position/velocity ECI fallback)
2. Multiplicative EKF (MEKF) attitude/bias estimator + gamma_obs
3. Online RLS capability estimator with Kulhavy (1987) rank-1 directional forgetting + AMS
4. Classical LQR (CARE analytical) + ESO disturbance observer + underactuated RW/MTQ law
5. Fault symptom extractor
6. M0-M4 control-validity supervisor (v3 physics infeasibility detector)
7. 30-dim onboard observation + Actor MLP (float64 / float32 / int8-actor)
8. Deterministic authority gate (rho * alpha * G) with eps_g = 0.015 N*m
9. Capability-aware RW + MTQ box-constrained Gauss-Seidel allocator
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from adcs.deploy.types import DeployCommands, DeployMeasurements

MODE_CODES: dict[str, int] = {
    "M0_NOMINAL": 0,
    "M1_SUSPECTED_DEGRADATION": 1,
    "M2_CONFIRMED_DEGRADATION": 2,
    "M3_UNKNOWN_INVALID_UNSAFE": 3,
    "M4_RECOVERY": 4,
}
MODE_NAMES: tuple[str, ...] = (
    "M0_NOMINAL",
    "M1_SUSPECTED_DEGRADATION",
    "M2_CONFIRMED_DEGRADATION",
    "M3_UNKNOWN_INVALID_UNSAFE",
    "M4_RECOVERY",
)
MODE_TRUST_MAP: dict[int, float] = {0: 1.0, 1: 0.6, 2: 0.85, 3: 0.0, 4: 0.5}

DEFAULT_WEIGHTS_NPZ = Path(__file__).resolve().parent / "artifacts" / "a10_seed90001_actor.npz"


@dataclass(frozen=True)
class DeploySpacecraftParams:
    """Reference spacecraft & controller configuration matching `spacecraft_config.yaml`."""

    inertia_diag_kg_m2: tuple[float, float, float] = (
        16.6666666667,
        16.6666666667,
        16.6666666667,
    )
    rw_rotor_j_kg_m2: float = 0.0149
    rw_tau_lim_nm: float = 0.15
    rw_h_lim_nms: float = 6.0
    rw_tau_c_s: float = 0.1
    mtq_m_lim_am2: float = 2.0
    eps_g_nm: float = 0.015


# ---------------------------------------------------------------------------
# Pure-NumPy quaternion & geometry helpers (scalar-first Hamilton [w, x, y, z])
# ---------------------------------------------------------------------------


def _skew(v: NDArray[Any], dt: Any) -> NDArray[Any]:
    return np.array(
        [
            [0.0, -v[2], v[1]],
            [v[2], 0.0, -v[0]],
            [-v[1], v[0], 0.0],
        ],
        dtype=dt,
    )


def _qnorm(q: NDArray[Any], dt: Any) -> NDArray[Any]:
    arr = np.asarray(q, dtype=dt)
    n = np.linalg.norm(arr)
    if float(n) <= 1e-15:
        raise ValueError("Cannot normalize near-zero quaternion")
    return (arr / n).astype(dt, copy=False)


def _qcanon(q: NDArray[Any], dt: Any) -> NDArray[Any]:
    qn = _qnorm(q, dt)
    return (-qn).astype(dt, copy=False) if qn[0] < 0.0 else qn


def _qconj(q: NDArray[Any], dt: Any) -> NDArray[Any]:
    return np.array([q[0], -q[1], -q[2], -q[3]], dtype=dt)


def _qmul(p: NDArray[Any], q: NDArray[Any], dt: Any) -> NDArray[Any]:
    pw, px, py, pz = p[0], p[1], p[2], p[3]
    qw, qx, qy, qz = q[0], q[1], q[2], q[3]
    return np.array(
        [
            pw * qw - px * qx - py * qy - pz * qz,
            pw * qx + px * qw + py * qz - pz * qy,
            pw * qy - px * qz + py * qw + pz * qx,
            pw * qz + px * qy - py * qx + pz * qw,
        ],
        dtype=dt,
    )


def _qdcm(q: NDArray[Any], dt: Any) -> NDArray[Any]:
    qn = _qnorm(q, dt)
    w, x, y, z = qn[0], qn[1], qn[2], qn[3]
    one = dt(1.0)
    two = dt(2.0)
    return np.array(
        [
            [one - two * (y * y + z * z), two * (x * y - w * z), two * (x * z + w * y)],
            [two * (x * y + w * z), one - two * (x * x + z * z), two * (y * z - w * x)],
            [two * (x * z - w * y), two * (y * z + w * x), one - two * (x * x + y * y)],
        ],
        dtype=dt,
    )


def _dcm_to_quat(r: NDArray[Any], dt: Any) -> NDArray[Any]:
    tr = float(r[0, 0] + r[1, 1] + r[2, 2])
    if tr > 0.0:
        s = 2.0 * math.sqrt(tr + 1.0)
        q = [
            0.25 * s,
            (float(r[2, 1]) - float(r[1, 2])) / s,
            (float(r[0, 2]) - float(r[2, 0])) / s,
            (float(r[1, 0]) - float(r[0, 1])) / s,
        ]
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = 2.0 * math.sqrt(1.0 + float(r[0, 0]) - float(r[1, 1]) - float(r[2, 2]))
        q = [
            (float(r[2, 1]) - float(r[1, 2])) / s,
            0.25 * s,
            (float(r[0, 1]) + float(r[1, 0])) / s,
            (float(r[0, 2]) + float(r[2, 0])) / s,
        ]
    elif r[1, 1] > r[2, 2]:
        s = 2.0 * math.sqrt(1.0 + float(r[1, 1]) - float(r[0, 0]) - float(r[2, 2]))
        q = [
            (float(r[0, 2]) - float(r[2, 0])) / s,
            (float(r[0, 1]) + float(r[1, 0])) / s,
            0.25 * s,
            (float(r[1, 2]) + float(r[2, 1])) / s,
        ]
    else:
        s = 2.0 * math.sqrt(1.0 + float(r[2, 2]) - float(r[0, 0]) - float(r[1, 1]))
        q = [
            (float(r[1, 0]) - float(r[0, 1])) / s,
            (float(r[0, 2]) + float(r[2, 0])) / s,
            (float(r[1, 2]) + float(r[2, 1])) / s,
            0.25 * s,
        ]
    return _qcanon(np.array(q, dtype=dt), dt)


def _qfrom_rotvec(rv: NDArray[Any], dt: Any) -> NDArray[Any]:
    v = np.asarray(rv, dtype=dt)
    ang = float(np.linalg.norm(v))
    if ang < 1e-8:
        h = dt(0.5) * v
        return _qnorm(np.array([dt(1.0), h[0], h[1], h[2]], dtype=dt), dt)
    u = v / dt(ang)
    half = dt(0.5 * ang)
    s = dt(np.sin(half))
    c = dt(np.cos(half))
    return _qnorm(np.array([c, s * u[0], s * u[1], s * u[2]], dtype=dt), dt)


def _qerr_rotvec(q_err: NDArray[Any], dt: Any) -> NDArray[Any]:
    qc = _qcanon(q_err, dt)
    qv = qc[1:]
    vn = float(np.linalg.norm(qv))
    if vn < 1e-10:
        return (dt(2.0) * qv).astype(dt, copy=False)
    ang = dt(2.0) * dt(np.arctan2(vn, float(qc[0])))
    return ((ang / dt(vn)) * qv).astype(dt, copy=False)


def _solve_box_lsq(
    b_mat: NDArray[Any],
    target: NDArray[Any],
    u_min: NDArray[Any],
    u_max: NDArray[Any],
    *,
    reg: float,
    max_iters: int,
    dt: Any,
) -> NDArray[Any]:
    n = b_mat.shape[1]
    h = (b_mat.T @ b_mat + dt(reg) * np.eye(n, dtype=dt)).astype(dt, copy=False)
    g = (b_mat.T @ target).astype(dt, copy=False)
    try:
        u = np.linalg.solve(h, g).astype(dt, copy=False)
    except np.linalg.LinAlgError:
        u = np.zeros(n, dtype=dt)
    u = np.clip(u, u_min, u_max).astype(dt, copy=False)
    diag = np.diag(h)
    for _ in range(max_iters):
        max_delta = 0.0
        for i in range(n):
            if float(diag[i]) <= 1e-15 or float(u_max[i]) <= float(u_min[i]) + 1e-15:
                u[i] = dt(np.clip(u[i], u_min[i], u_max[i]))
                continue
            r_i = g[i] - np.dot(h[i], u) + diag[i] * u[i]
            u_new = np.clip(r_i / diag[i], u_min[i], u_max[i])
            max_delta = max(max_delta, abs(float(u_new) - float(u[i])))
            u[i] = dt(u_new)
        if max_delta < 1e-11:
            break
    return u


def _sym_pd_metrics(mat: NDArray[Any]) -> tuple[float, float, float, bool]:
    arr = np.asarray(mat, dtype=np.float64)
    asym = float(np.max(np.abs(arr - arr.T)))
    sym = 0.5 * (arr + arr.T)
    eigs = np.linalg.eigvalsh(sym)
    min_eig = float(np.min(eigs))
    max_eig = float(np.max(eigs))
    is_pd = bool(np.all(np.isfinite(eigs)) and min_eig > 0.0)
    cond = float(max_eig / max(min_eig, 1e-30)) if is_pd else float("inf")
    return min_eig, cond, asym, is_pd


class CCRController:
    """Self-contained pure-NumPy CCR v3 onboard flight-style controller."""

    def __init__(
        self,
        weights_npz: str | Path = DEFAULT_WEIGHTS_NPZ,
        *,
        precision: Literal["float64", "float32"] = "float64",
        zero_residual: bool = False,
        int8_actor: bool = False,
        params: DeploySpacecraftParams | None = None,
    ) -> None:
        if precision not in ("float64", "float32"):
            raise ValueError(f"Unsupported precision {precision!r}")
        self.precision = precision
        self._dt: Any = np.float64 if precision == "float64" else np.float32
        self._actor_dt: Any = self._dt
        self.zero_residual = bool(zero_residual)
        self.int8_actor = bool(int8_actor)
        self.params = DeploySpacecraftParams() if params is None else params

        dt: Any = self._dt
        self._inertia = np.diag(np.array(self.params.inertia_diag_kg_m2, dtype=dt))
        self._inertia_inv = np.diag(dt(1.0) / np.array(self.params.inertia_diag_kg_m2, dtype=dt))
        self._a_rw = np.eye(3, dtype=dt)
        self._a_rw_pinv = np.eye(3, dtype=dt)
        self._a_mtq = np.eye(3, dtype=dt)
        self._rotor_j = float(self.params.rw_rotor_j_kg_m2)
        self._tau_lim = float(self.params.rw_tau_lim_nm)
        self._h_lim = float(self.params.rw_h_lim_nms)
        self._tau_c = float(self.params.rw_tau_c_s)
        self._m_lim = float(self.params.mtq_m_lim_am2)
        self._action_scale_nm = float(self.params.eps_g_nm)

        # Analytical CARE LQR gains matching ClassicalLQRConfig.from_spacecraft
        j_mean = float(np.mean(np.array(self.params.inertia_diag_kg_m2, dtype=np.float64)))
        alpha_max = self._tau_lim / max(j_mean, 1e-9)
        wn = float(np.clip(1.82 * math.sqrt(alpha_max), 0.05, 0.8))
        kp_target = j_mean * (wn**2)
        kd_target = 2.0 * 1.05 * j_mean * wn
        r_t = 1.0 / max(kp_target**2, 1e-12)
        q_att = 1.0
        q_rate = max(1e-6, r_t * max(0.0, kd_target**2 - 2.0 * j_mean * kp_target))
        kp_val = math.sqrt(q_att / r_t)
        kd_val = math.sqrt(q_rate / r_t + 2.0 * j_mean * kp_val)
        self._kp = np.diag(np.full(3, kp_val, dtype=dt))
        self._kd = np.diag(np.full(3, kd_val, dtype=dt))
        self._max_slew_rate = float(np.clip(0.85 * math.sqrt(alpha_max), 0.04, 0.25))
        self._max_tau_req = 3.0 * self._tau_lim
        self._eso_dist_lim = 0.8 * self._tau_lim

        # Load MLP actor weights
        self._load_actor_weights(Path(weights_npz))
        self.reset()

    def _load_actor_weights(self, path: Path) -> None:
        with np.load(path) as data:
            raw = {
                k: np.asarray(data[k], dtype=np.float64)
                for k in ("w1", "b1", "w2", "b2", "w_mean", "b_mean")
            }
            if "action_scale_nm" in data:
                self._action_scale_nm = float(np.asarray(data["action_scale_nm"]).reshape(-1)[0])
        if self.int8_actor:
            q_dict: dict[str, NDArray[np.float32]] = {}
            for k, arr in raw.items():
                amax = float(np.max(np.abs(arr))) if arr.size else 0.0
                if amax <= 1e-12:
                    q_dict[k] = np.zeros_like(arr, dtype=np.float32)
                else:
                    scale = amax / 127.0
                    q_int = np.clip(np.round(arr / scale), -127.0, 127.0).astype(np.int8)
                    q_dict[k] = (q_int.astype(np.float32) * np.float32(scale)).astype(np.float32)
            self._actor_w = q_dict
            self._actor_dt = np.float32
        else:
            dt: Any = self._dt
            self._actor_w = {k: np.ascontiguousarray(v, dtype=dt) for k, v in raw.items()}
            self._actor_dt = dt

    def reset(
        self,
        *,
        q_ib_init: NDArray[Any] | None = None,
        omega_init: NDArray[Any] | None = None,
        time_s: float = 0.0,
    ) -> None:
        dt: Any = self._dt
        t0 = float(time_s)
        # Guidance fallback
        self._lvlh_prev_x: NDArray[Any] | None = None
        # MEKF state
        self._q_est = (
            np.array([1.0, 0.0, 0.0, 0.0], dtype=dt)
            if q_ib_init is None
            else _qnorm(np.asarray(q_ib_init, dtype=dt), dt)
        )
        self._omega_est = (
            np.zeros(3, dtype=dt) if omega_init is None else np.asarray(omega_init, dtype=dt).copy()
        )
        self._b_est = np.zeros(3, dtype=dt)
        p0 = np.diag(np.array([0.02**2] * 3 + [0.002**2] * 3, dtype=dt))
        self._p_mekf = p0
        self._last_st_update_t = t0
        self._last_gyro_valid_t = t0
        self._innov_ema = 0.0
        self._consecutive_rejects = 0
        self._prev_st_q: NDArray[Any] | None = None
        self._consistent_reacq_count = 0

        # Online RLS (Kulhavy 1987 directional forgetting)
        self._rls_theta = np.zeros((3, 2), dtype=dt)
        self._rls_theta[:, 0] = dt(1.0)
        init_b_std = max(1e-5, 0.015 * self._tau_lim)
        self._rls_p = np.zeros((3, 2, 2), dtype=dt)
        for i in range(3):
            self._rls_p[i] = np.diag(np.array([0.05**2, init_b_std**2], dtype=dt))
        self._rls_prev_speed: NDArray[Any] | None = None
        self._rls_prev_time: float | None = None
        self._rls_pred_tau_lag = np.zeros(3, dtype=dt)
        self._rls_last_valid_t = 0.0
        self._rls_residual_ema = np.zeros(3, dtype=dt)
        self._rls_dead_count = np.zeros(3, dtype=int)
        self._rls_unexcited_time = np.zeros(3, dtype=np.float64)

        # ESO state
        self._eso_omega_hat = np.zeros(3, dtype=dt)
        self._eso_d_hat = np.zeros(3, dtype=dt)
        self._eso_initialized = False

        # Symptoms state
        self._sym_prev_speed: NDArray[Any] | None = None
        self._sym_resid_ema = np.zeros(3, dtype=dt)
        self._sym_expected_tau_rw = np.zeros(3, dtype=dt)
        self._sym_deficit_ema = 0.0
        self._sym_wall_deficit_ema = 0.0
        self._sym_dist_ema = np.zeros(3, dtype=dt)
        self._sym_h_tot_hist: deque[tuple[float, NDArray[Any]]] = deque(maxlen=65)
        self._sym_h_dot_ext_ema = np.zeros(3, dtype=dt)
        self._sym_infeas_score_ema = 0.0

        # Supervisor state
        self._sup_mode = 0
        self._sup_suspect = 0
        self._sup_confirm = 0
        self._sup_contradict = 0
        self._sup_healthy = 0
        self._sup_recovery_hold = 0
        self._sup_infeasible_cnt = 0
        self._sup_mom_infeasible_cnt = 0
        self._sup_wall_infeasible_cnt = 0
        self._sup_infeasible_latched = False

        # Gate + Controller state
        self._alpha_filtered = 0.0
        self._last_rw_cmd: NDArray[Any] | None = None
        self._last_tau_req = np.zeros(3, dtype=dt)
        self._last_tau_alloc = np.zeros(3, dtype=dt)
        self._has_last_cmd = False
        self._last_allocated_tau = np.zeros(3, dtype=dt)
        self._eso_expected_tau_lag = np.zeros(3, dtype=dt)
        self._prev_tau_rl_gated = np.zeros(3, dtype=dt)
        self._ua_count = 0
        self._ua_clear_count = 0
        self._ua_axis_latched: NDArray[Any] | None = None

    def get_state(self) -> dict[str, Any]:
        """Serialize complete stateful controller state to JSON-compatible dictionary."""
        return {
            "precision": self.precision,
            "zero_residual": self.zero_residual,
            "int8_actor": self.int8_actor,
            "q_est": self._q_est.tolist(),
            "omega_est": self._omega_est.tolist(),
            "b_est": self._b_est.tolist(),
            "p_mekf": self._p_mekf.tolist(),
            "last_st_update_t": self._last_st_update_t,
            "last_gyro_valid_t": self._last_gyro_valid_t,
            "innov_ema": self._innov_ema,
            "consecutive_rejects": self._consecutive_rejects,
            "prev_st_q": None if self._prev_st_q is None else self._prev_st_q.tolist(),
            "consistent_reacq_count": self._consistent_reacq_count,
            "rls_theta": self._rls_theta.tolist(),
            "rls_p": self._rls_p.tolist(),
            "rls_prev_speed": None
            if self._rls_prev_speed is None
            else self._rls_prev_speed.tolist(),
            "rls_prev_time": self._rls_prev_time,
            "rls_pred_tau_lag": self._rls_pred_tau_lag.tolist(),
            "rls_last_valid_t": self._rls_last_valid_t,
            "rls_residual_ema": self._rls_residual_ema.tolist(),
            "rls_dead_count": self._rls_dead_count.tolist(),
            "rls_unexcited_time": self._rls_unexcited_time.tolist(),
            "eso_omega_hat": self._eso_omega_hat.tolist(),
            "eso_d_hat": self._eso_d_hat.tolist(),
            "eso_initialized": self._eso_initialized,
            "sym_prev_speed": None
            if self._sym_prev_speed is None
            else self._sym_prev_speed.tolist(),
            "sym_resid_ema": self._sym_resid_ema.tolist(),
            "sym_expected_tau_rw": self._sym_expected_tau_rw.tolist(),
            "sym_deficit_ema": self._sym_deficit_ema,
            "sym_wall_deficit_ema": self._sym_wall_deficit_ema,
            "sym_dist_ema": self._sym_dist_ema.tolist(),
            "sym_h_tot_hist": [[float(t), arr.tolist()] for t, arr in self._sym_h_tot_hist],
            "sym_h_dot_ext_ema": self._sym_h_dot_ext_ema.tolist(),
            "sym_infeas_score_ema": self._sym_infeas_score_ema,
            "sup_mode": self._sup_mode,
            "sup_suspect": self._sup_suspect,
            "sup_confirm": self._sup_confirm,
            "sup_contradict": self._sup_contradict,
            "sup_healthy": self._sup_healthy,
            "sup_recovery_hold": self._sup_recovery_hold,
            "sup_infeasible_cnt": self._sup_infeasible_cnt,
            "sup_mom_infeasible_cnt": self._sup_mom_infeasible_cnt,
            "sup_wall_infeasible_cnt": self._sup_wall_infeasible_cnt,
            "sup_infeasible_latched": self._sup_infeasible_latched,
            "alpha_filtered": self._alpha_filtered,
            "last_rw_cmd": None if self._last_rw_cmd is None else self._last_rw_cmd.tolist(),
            "last_tau_req": self._last_tau_req.tolist(),
            "last_tau_alloc": self._last_tau_alloc.tolist(),
            "has_last_cmd": self._has_last_cmd,
            "last_allocated_tau": self._last_allocated_tau.tolist(),
            "eso_expected_tau_lag": self._eso_expected_tau_lag.tolist(),
            "prev_tau_rl_gated": self._prev_tau_rl_gated.tolist(),
            "ua_count": self._ua_count,
            "ua_clear_count": self._ua_clear_count,
            "ua_axis_latched": None
            if self._ua_axis_latched is None
            else self._ua_axis_latched.tolist(),
            "lvlh_prev_x": None if self._lvlh_prev_x is None else self._lvlh_prev_x.tolist(),
        }

    def set_state(self, state: dict[str, Any]) -> None:
        """Restore complete stateful controller state from `get_state()` payload."""
        dt: Any = self._dt
        self._q_est = np.array(state["q_est"], dtype=dt)
        self._omega_est = np.array(state["omega_est"], dtype=dt)
        self._b_est = np.array(state["b_est"], dtype=dt)
        self._p_mekf = np.array(state["p_mekf"], dtype=dt)
        self._last_st_update_t = float(state["last_st_update_t"])
        self._last_gyro_valid_t = float(state["last_gyro_valid_t"])
        self._innov_ema = float(state["innov_ema"])
        self._consecutive_rejects = int(state["consecutive_rejects"])
        self._prev_st_q = (
            None if state["prev_st_q"] is None else np.array(state["prev_st_q"], dtype=dt)
        )
        self._consistent_reacq_count = int(state["consistent_reacq_count"])
        self._rls_theta = np.array(state["rls_theta"], dtype=dt)
        self._rls_p = np.array(state["rls_p"], dtype=dt)
        self._rls_prev_speed = (
            None if state["rls_prev_speed"] is None else np.array(state["rls_prev_speed"], dtype=dt)
        )
        self._rls_prev_time = (
            None if state["rls_prev_time"] is None else float(state["rls_prev_time"])
        )
        self._rls_pred_tau_lag = np.array(state["rls_pred_tau_lag"], dtype=dt)
        self._rls_last_valid_t = float(state["rls_last_valid_t"])
        self._rls_residual_ema = np.array(state["rls_residual_ema"], dtype=dt)
        self._rls_dead_count = np.array(state["rls_dead_count"], dtype=int)
        self._rls_unexcited_time = np.array(state["rls_unexcited_time"], dtype=np.float64)
        self._eso_omega_hat = np.array(state["eso_omega_hat"], dtype=dt)
        self._eso_d_hat = np.array(state["eso_d_hat"], dtype=dt)
        self._eso_initialized = bool(state["eso_initialized"])
        self._sym_prev_speed = (
            None if state["sym_prev_speed"] is None else np.array(state["sym_prev_speed"], dtype=dt)
        )
        self._sym_resid_ema = np.array(state["sym_resid_ema"], dtype=dt)
        self._sym_expected_tau_rw = np.array(state["sym_expected_tau_rw"], dtype=dt)
        self._sym_deficit_ema = float(state["sym_deficit_ema"])
        self._sym_wall_deficit_ema = float(state["sym_wall_deficit_ema"])
        self._sym_dist_ema = np.array(state["sym_dist_ema"], dtype=dt)
        self._sym_h_tot_hist = deque(
            [(float(t), np.array(arr, dtype=dt)) for t, arr in state["sym_h_tot_hist"]],
            maxlen=65,
        )
        self._sym_h_dot_ext_ema = np.array(state["sym_h_dot_ext_ema"], dtype=dt)
        self._sym_infeas_score_ema = float(state["sym_infeas_score_ema"])
        self._sup_mode = int(state["sup_mode"])
        self._sup_suspect = int(state["sup_suspect"])
        self._sup_confirm = int(state["sup_confirm"])
        self._sup_contradict = int(state["sup_contradict"])
        self._sup_healthy = int(state["sup_healthy"])
        self._sup_recovery_hold = int(state["sup_recovery_hold"])
        self._sup_infeasible_cnt = int(state["sup_infeasible_cnt"])
        self._sup_mom_infeasible_cnt = int(state["sup_mom_infeasible_cnt"])
        self._sup_wall_infeasible_cnt = int(state["sup_wall_infeasible_cnt"])
        self._sup_infeasible_latched = bool(state["sup_infeasible_latched"])
        self._alpha_filtered = float(state["alpha_filtered"])
        self._last_rw_cmd = (
            None if state["last_rw_cmd"] is None else np.array(state["last_rw_cmd"], dtype=dt)
        )
        self._last_tau_req = np.array(state["last_tau_req"], dtype=dt)
        self._last_tau_alloc = np.array(state["last_tau_alloc"], dtype=dt)
        self._has_last_cmd = bool(state["has_last_cmd"])
        self._last_allocated_tau = np.array(state["last_allocated_tau"], dtype=dt)
        self._eso_expected_tau_lag = np.array(state["eso_expected_tau_lag"], dtype=dt)
        self._prev_tau_rl_gated = np.array(state["prev_tau_rl_gated"], dtype=dt)
        self._ua_count = int(state["ua_count"])
        self._ua_clear_count = int(state["ua_clear_count"])
        self._ua_axis_latched = (
            None
            if state["ua_axis_latched"] is None
            else np.array(state["ua_axis_latched"], dtype=dt)
        )
        self._lvlh_prev_x = (
            None if state["lvlh_prev_x"] is None else np.array(state["lvlh_prev_x"], dtype=dt)
        )

    # ------------------------------------------------------------------
    # Sub-blocks
    # ------------------------------------------------------------------

    def _resolve_reference(self, m: DeployMeasurements) -> tuple[NDArray[Any], NDArray[Any]]:
        dt: Any = self._dt
        if m.ref_q_ir is not None and m.ref_omega_r is not None:
            return _qnorm(np.asarray(m.ref_q_ir, dtype=dt), dt), np.asarray(m.ref_omega_r, dtype=dt)
        if m.position_eci_m is None or m.velocity_eci_m_s is None:
            raise ValueError("DeployMeasurements requires either ref_q_ir/ref_omega_r or ECI state")
        r = np.asarray(m.position_eci_m, dtype=dt)
        v = np.asarray(m.velocity_eci_m_s, dtype=dt)
        r_norm = float(np.linalg.norm(r))
        z_hat = (-r / dt(r_norm)).astype(dt, copy=False)
        v_proj = v - dt(np.dot(v, z_hat)) * z_hat
        vpn = float(np.linalg.norm(v_proj))
        if vpn > 1e-9:
            x_hat = (v_proj / dt(vpn)).astype(dt, copy=False)
        elif self._lvlh_prev_x is not None:
            x_proj = self._lvlh_prev_x - dt(np.dot(self._lvlh_prev_x, z_hat)) * z_hat
            x_hat = (x_proj / dt(np.linalg.norm(x_proj))).astype(dt, copy=False)
        else:
            trial = np.array([1.0, 0.0, 0.0], dtype=dt)
            if abs(float(np.dot(trial, z_hat))) > 0.9:
                trial = np.array([0.0, 1.0, 0.0], dtype=dt)
            x_proj = trial - dt(np.dot(trial, z_hat)) * z_hat
            x_hat = (x_proj / dt(np.linalg.norm(x_proj))).astype(dt, copy=False)
        y_hat = np.cross(z_hat, x_hat).astype(dt, copy=False)
        y_hat = (y_hat / dt(np.linalg.norm(y_hat))).astype(dt, copy=False)
        x_hat = np.cross(y_hat, z_hat).astype(dt, copy=False)
        r_ir = np.column_stack((x_hat, y_hat, z_hat)).astype(dt, copy=False)
        q_ir = _dcm_to_quat(r_ir, dt)
        omega_orb_eci = np.cross(r, v) / dt(r_norm * r_norm)
        omega_ref_r = (r_ir.T @ omega_orb_eci).astype(dt, copy=False)
        self._lvlh_prev_x = x_hat.copy()
        return q_ir, omega_ref_r

    def _step_mekf(self, m: DeployMeasurements, dt_s: float) -> dict[str, Any]:
        dt: Any = self._dt
        t = float(m.time_s)
        dt_f = float(dt_s)
        gyro = np.asarray(m.gyro_rad_s, dtype=dt)
        st_q = np.asarray(m.st_q_ib, dtype=dt)
        gyro_ok = bool(m.gyro_valid and np.all(np.isfinite(gyro)))
        st_ok = bool(
            m.st_valid and np.all(np.isfinite(st_q)) and float(np.linalg.norm(st_q)) > 1e-6
        )
        mag_ok = bool(m.mag_valid and np.all(np.isfinite(np.asarray(m.mag_body_t, dtype=dt))))

        if gyro_ok:
            omega_hat = (gyro - self._b_est).astype(dt, copy=False)
            self._omega_est = omega_hat.copy()
            self._last_gyro_valid_t = t
            self._q_est = _qnorm(
                _qmul(self._q_est, _qfrom_rotvec(omega_hat * dt(dt_f), dt), dt), dt
            )

            f_mat = np.zeros((6, 6), dtype=dt)
            f_mat[:3, :3] = -_skew(omega_hat, dt)
            f_mat[:3, 3:] = -np.eye(3, dtype=dt)
            phi = (
                np.eye(6, dtype=dt) + f_mat * dt(dt_f) + dt(0.5) * (f_mat @ f_mat) * dt(dt_f * dt_f)
            ).astype(dt, copy=False)

            sig_v2 = 3e-4**2
            sig_u2 = 3e-5**2
            q_d = np.zeros((6, 6), dtype=dt)
            q_d[:3, :3] = dt(sig_v2 * (dt_f * dt_f) + (1.0 / 3.0) * sig_u2 * (dt_f**3)) * np.eye(
                3, dtype=dt
            )
            q_d[:3, 3:] = dt(-0.5 * sig_u2 * (dt_f**2)) * np.eye(3, dtype=dt)
            q_d[3:, :3] = dt(-0.5 * sig_u2 * (dt_f**2)) * np.eye(3, dtype=dt)
            q_d[3:, 3:] = dt(sig_u2 * dt_f) * np.eye(3, dtype=dt)
            self._p_mekf = (phi @ self._p_mekf @ phi.T + q_d).astype(dt, copy=False)
        else:
            self._q_est = _qnorm(
                _qmul(self._q_est, _qfrom_rotvec(self._omega_est * dt(dt_f), dt), dt), dt
            )
            self._p_mekf[:3, :3] = (
                self._p_mekf[:3, :3] + dt((0.05 * dt_f) ** 2) * np.eye(3, dtype=dt)
            ).astype(dt, copy=False)
            self._p_mekf[3:, 3:] = (
                self._p_mekf[3:, 3:] + dt((0.01 * dt_f) ** 2) * np.eye(3, dtype=dt)
            ).astype(dt, copy=False)

        innov_norm = 0.0
        rejected = False
        if st_ok:
            q_st = _qnorm(st_q, dt)
            q_innov = _qcanon(_qmul(_qconj(self._q_est, dt), q_st, dt), dt)
            y = _qerr_rotvec(q_innov, dt)
            h_mat = np.zeros((3, 6), dtype=dt)
            h_mat[:, :3] = np.eye(3, dtype=dt)
            age_pen = 1.0 + 2.0 * max(0.0, float(m.st_age_s))
            r_mat = (dt((6e-4**2) * age_pen) * np.eye(3, dtype=dt)).astype(dt, copy=False)
            s_mat = (h_mat @ self._p_mekf @ h_mat.T + r_mat).astype(dt, copy=False)
            try:
                s_inv_y = np.linalg.solve(s_mat, y)
                maha2 = float(np.dot(y, s_inv_y))
                innov_norm = float(math.sqrt(max(0.0, maha2)))
            except np.linalg.LinAlgError:
                maha2 = float("inf")
                innov_norm = float("inf")

            a_ema = 0.25
            self._innov_ema = (1.0 - a_ema) * self._innov_ema + a_ema * min(innov_norm, 50.0)

            st_kin_ok = False
            if self._prev_st_q is not None:
                q_pred_st = _qnorm(
                    _qmul(self._prev_st_q, _qfrom_rotvec(self._omega_est * dt(dt_f), dt), dt), dt
                )
                delta_st = float(
                    np.linalg.norm(
                        _qerr_rotvec(_qcanon(_qmul(_qconj(q_pred_st, dt), q_st, dt), dt), dt)
                    )
                )
                st_kin_ok = delta_st < 0.04
            self._prev_st_q = q_st.copy()

            innov_angle_rad = float(np.linalg.norm(y))
            stale_outage = (t - self._last_st_update_t) > 2.0
            if maha2 > 25.0 and st_kin_ok:
                if stale_outage and innov_angle_rad < 0.45:
                    self._consistent_reacq_count += 1
                else:
                    self._consistent_reacq_count = 0
            else:
                self._consistent_reacq_count = 0

            reacquire = self._consistent_reacq_count >= 3
            if reacquire:
                self._p_mekf[:3, 3:] = dt(0.0)
                self._p_mekf[3:, :3] = dt(0.0)
                self._p_mekf[:3, :3] = (
                    self._p_mekf[:3, :3] + dt(max(innov_angle_rad, 0.05) ** 2) * np.eye(3, dtype=dt)
                ).astype(dt, copy=False)
                self._p_mekf[3:, 3:] = (
                    self._p_mekf[3:, 3:] + dt(0.005**2) * np.eye(3, dtype=dt)
                ).astype(dt, copy=False)
                s_mat = (h_mat @ self._p_mekf @ h_mat.T + r_mat).astype(dt, copy=False)

            if maha2 <= 25.0 or reacquire or not gyro_ok:
                k_gain = (self._p_mekf @ h_mat.T @ np.linalg.inv(s_mat)).astype(dt, copy=False)
                dx = (k_gain @ y).astype(dt, copy=False)
                self._q_est = _qnorm(_qmul(self._q_est, _qfrom_rotvec(dx[:3], dt), dt), dt)
                self._b_est = (self._b_est + dx[3:]).astype(dt, copy=False)
                ikh = (np.eye(6, dtype=dt) - k_gain @ h_mat).astype(dt, copy=False)
                self._p_mekf = (ikh @ self._p_mekf @ ikh.T + k_gain @ r_mat @ k_gain.T).astype(
                    dt, copy=False
                )
                self._p_mekf = (dt(0.5) * (self._p_mekf + self._p_mekf.T)).astype(dt, copy=False)
                self._last_st_update_t = t - max(0.0, float(m.st_age_s))
                self._consecutive_rejects = 0
                self._consistent_reacq_count = 0
                if not gyro_ok:
                    self._omega_est = (
                        dt(0.8) * self._omega_est + dt(0.2) * (y / dt(max(dt_f, 1e-3)))
                    ).astype(dt, copy=False)
            else:
                rejected = True
                self._consecutive_rejects += 1
        else:
            self._innov_ema = max(self._innov_ema, 0.0)

        data_age_s = max(0.0, t - self._last_st_update_t)
        blackout = (not gyro_ok and not st_ok) or (data_age_s > 120.0 and not gyro_ok)
        valid = bool(
            not blackout
            and np.all(np.isfinite(self._q_est))
            and np.all(np.isfinite(self._omega_est))
            and np.all(np.isfinite(self._p_mekf))
        )

        p_att = self._p_mekf[:3, :3]
        att_std = np.sqrt(np.maximum(np.diag(p_att), dt(0.0)))
        att_std_rms = float(np.sqrt(np.mean(att_std**2)))
        if valid:
            st_acc = st_ok and not rejected
            if not gyro_ok and not st_acc:
                gamma_obs = 0.0
            else:
                f_cov = math.exp(-max(0.0, att_std_rms - 0.003) / 0.025)
                f_age = math.exp(-max(0.0, data_age_s - 0.6) / 6.0)
                f_innov = math.exp(-max(0.0, self._innov_ema - 3.5) / 8.0)
                if gyro_ok and st_acc:
                    f_sens = 1.0
                elif gyro_ok:
                    f_sens = 0.65
                else:
                    f_sens = 0.35
                gamma_obs = float(np.clip(f_cov * f_age * f_innov * f_sens, 0.0, 1.0))
        else:
            gamma_obs = 0.0

        min_eig, cond_mekf, asym_mekf, pd_mekf = _sym_pd_metrics(self._p_mekf)
        return {
            "q_est": self._q_est.copy(),
            "omega_est": self._omega_est.copy(),
            "b_est": self._b_est.copy(),
            "att_std": att_std,
            "gamma_obs": gamma_obs,
            "data_age_s": data_age_s,
            "valid": valid,
            "innov_ema": self._innov_ema,
            "gyro_ok": gyro_ok,
            "st_ok": st_ok,
            "mag_ok": mag_ok,
            "mekf_min_eig": min_eig,
            "mekf_cond": cond_mekf,
            "mekf_asym": asym_mekf,
            "mekf_is_pd": pd_mekf,
        }

    def _step_rls(self, m: DeployMeasurements, dt_s: float) -> dict[str, Any]:
        dt: Any = self._dt
        t = float(m.time_s)
        dt_f = max(float(dt_s), 1e-4)
        rw_speeds = np.asarray(m.rw_speed_rad_s, dtype=dt)
        rw_valid = m.rw_speed_valid
        any_rw_valid = any(rw_valid) and bool(np.all(np.isfinite(rw_speeds)))
        if any_rw_valid:
            self._rls_last_valid_t = t

        exc_thresh = 0.0075
        meas_noise = 0.006
        q_gain = 1.5e-4
        q_bias = 0.0015**2
        lam = 0.96
        guard_margin = 0.24
        abrupt_thresh = 0.16 * self._tau_lim

        if self._has_last_cmd and self._rls_prev_speed is not None and any_rw_valid:
            assert self._last_rw_cmd is not None
            u_cmd = np.clip(self._last_rw_cmd, dt(-self._tau_lim), dt(self._tau_lim)).astype(
                dt, copy=False
            )
            if self._tau_c > 1e-6:
                decay = dt(math.exp(-dt_f / self._tau_c))
                c = dt(self._tau_c / dt_f) * (dt(1.0) - decay)
                u_avg = (u_cmd + (self._rls_pred_tau_lag - u_cmd) * c).astype(dt, copy=False)
                self._rls_pred_tau_lag = (u_cmd + (self._rls_pred_tau_lag - u_cmd) * decay).astype(
                    dt, copy=False
                )
            else:
                u_avg = u_cmd
                self._rls_pred_tau_lag = u_cmd.copy()

            wall_tol = 0.003 * self._h_lim
            for i in range(3):
                if not rw_valid[i]:
                    self._rls_p[i, 0, 0] = min(dt(0.25), self._rls_p[i, 0, 0] + dt(0.01))
                    continue
                h_now = self._rotor_j * float(rw_speeds[i])
                h_prev = self._rotor_j * float(self._rls_prev_speed[i])
                if abs(h_now) >= self._h_lim - wall_tol and abs(h_prev) >= self._h_lim - wall_tol:
                    continue

                tau_meas = dt(-(h_now - h_prev) / dt_f)
                u_eff_i = u_avg[i]
                excited = abs(float(u_eff_i)) >= exc_thresh
                self._rls_unexcited_time[i] = 0.0 if excited else self._rls_unexcited_time[i] + dt_f

                pred_val = u_eff_i * self._rls_theta[i, 0] + self._rls_theta[i, 1]
                resid = tau_meas - pred_val
                self._rls_residual_ema[i] = dt(0.8) * self._rls_residual_ema[i] + dt(0.2) * dt(
                    abs(float(resid))
                )

                dead_sig = (
                    excited
                    and abs(float(tau_meas)) < 0.015 * self._tau_lim
                    and abs(float(u_eff_i) + float(self._rls_theta[i, 1])) > 0.12 * self._tau_lim
                )
                self._rls_dead_count[i] = (self._rls_dead_count[i] + 1) if dead_sig else 0

                if self._rls_dead_count[i] >= 3:
                    phi = np.array([u_eff_i, dt(0.0)], dtype=dt)
                    self._rls_theta[i, 1] = dt(0.85) * self._rls_theta[i, 1]
                elif excited:
                    phi = np.array([u_eff_i, dt(1.0)], dtype=dt)
                else:
                    phi = np.array([dt(0.0), dt(1.0)], dtype=dt)

                p_cur = self._rls_p[i].copy()
                p_phi = (p_cur @ phi).astype(dt, copy=False)
                denom = float(np.dot(phi, p_phi))
                if denom > 1e-18 and lam < 1.0:
                    p_pred = (
                        p_cur + dt((1.0 - lam) / lam) * np.outer(p_phi, p_phi) / dt(denom)
                    ).astype(dt, copy=False)
                else:
                    p_pred = p_cur
                if excited:
                    p_pred[0, 0] += dt(q_gain)
                p_pred[1, 1] += dt(q_bias)
                p_pred[0, 0] = min(p_pred[0, 0], dt(0.25))
                p_pred[1, 1] = min(p_pred[1, 1], dt((0.5 * self._tau_lim) ** 2))

                if abs(float(resid)) > abrupt_thresh and excited:
                    p_pred[0, 0] = min(dt(0.25), p_pred[0, 0] + dt(0.08))
                    p_pred[1, 1] = min(
                        dt((0.5 * self._tau_lim) ** 2),
                        p_pred[1, 1] + dt((0.15 * self._tau_lim) ** 2),
                    )

                r_var = dt(meas_noise**2)
                s_val = float(np.dot(phi, p_pred @ phi)) + float(r_var)
                k_vec = ((p_pred @ phi) / dt(s_val)).astype(dt, copy=False)
                self._rls_theta[i] = (self._rls_theta[i] + k_vec * resid).astype(dt, copy=False)
                self._rls_theta[i, 0] = dt(np.clip(float(self._rls_theta[i, 0]), 0.0, 1.25))
                self._rls_theta[i, 1] = dt(
                    np.clip(float(self._rls_theta[i, 1]), -self._tau_lim, self._tau_lim)
                )
                ikh = (np.eye(2, dtype=dt) - np.outer(k_vec, phi)).astype(dt, copy=False)
                p_upd = (ikh @ p_pred @ ikh.T + np.outer(k_vec, k_vec) * r_var).astype(
                    dt, copy=False
                )
                self._rls_p[i] = (dt(0.5) * (p_upd + p_upd.T)).astype(dt, copy=False)

        if any_rw_valid:
            self._rls_prev_speed = rw_speeds.copy()
            self._rls_prev_time = t

        stale = (t - self._rls_last_valid_t) > 5.0
        cap_valid = bool(any_rw_valid and not stale)

        g_hat = np.zeros(3, dtype=np.float64)
        g_min = np.zeros(3, dtype=np.float64)
        b_hat = np.zeros(3, dtype=np.float64)
        b_bnd = np.zeros(3, dtype=np.float64)
        pos_cap = np.zeros(3, dtype=np.float64)
        neg_cap = np.zeros(3, dtype=np.float64)
        confs = np.zeros(3, dtype=np.float64)
        w_valid = [False, False, False]

        min_rls_eig = float("inf")
        max_rls_cond = 0.0
        all_rls_pd = True
        for i in range(3):
            meig, cnd, _, ispd = _sym_pd_metrics(self._rls_p[i])
            min_rls_eig = min(min_rls_eig, meig)
            max_rls_cond = max(max_rls_cond, cnd)
            all_rls_pd = all_rls_pd and ispd

            gi = float(self._rls_theta[i, 0])
            bi = float(self._rls_theta[i, 1])
            g_std = math.sqrt(max(0.0, float(self._rls_p[i, 0, 0])))
            b_std = math.sqrt(max(0.0, float(self._rls_p[i, 1, 1])))
            g_hat[i] = gi
            b_hat[i] = bi
            g_min[i] = float(np.clip(gi - 2.0 * g_std, 0.0, 1.0))
            b_bnd[i] = min(self._tau_lim, 2.0 * b_std)

            h_i = self._rotor_j * float(rw_speeds[i]) if rw_valid[i] else 0.0
            pf = 1.0
            nf = 1.0
            if h_i > self._h_lim - guard_margin:
                nf = float(np.clip((self._h_lim - h_i) / guard_margin, 0.0, 1.0))
            if h_i < -self._h_lim + guard_margin:
                pf = float(np.clip((self._h_lim + h_i) / guard_margin, 0.0, 1.0))
            pos_cap[i] = self._tau_lim * gi * pf
            neg_cap[i] = self._tau_lim * gi * nf

            rn = float(self._rls_residual_ema[i]) / self._tau_lim
            ci = math.exp(-g_std / 0.20) * math.exp(-max(0.0, rn - 0.07) / 0.25)
            if self._rls_unexcited_time[i] > 10.0 and gi > 0.5:
                ci = min(ci, 0.85)
            if not rw_valid[i] or stale:
                ci = 0.0
            confs[i] = float(np.clip(ci, 0.0, 1.0))
            w_valid[i] = bool(rw_valid[i] and not stale)

        cap_conf = float(np.clip(np.mean(confs), 0.0, 1.0)) if cap_valid else 0.0

        # Axis-aligned AMS support functions for A_rw = I_3
        h_nom = np.zeros(3, dtype=np.float64)
        h_cons = np.zeros(3, dtype=np.float64)
        m_dir = np.zeros(3, dtype=np.float64)
        for ax in range(3):
            if w_valid[ax]:
                h_n = self._tau_lim
                ratio = g_min[ax] / max(g_hat[ax], 1e-6) if g_hat[ax] > 1e-6 else 0.0
                p_c = max(0.0, pos_cap[ax] * min(1.0, ratio) - b_bnd[ax])
                n_c = max(0.0, neg_cap[ax] * min(1.0, ratio) - b_bnd[ax])
                h_c = min(p_c, n_c)
            else:
                h_n = 0.0
                h_c = 0.0
            h_nom[ax] = h_n
            h_cons[ax] = h_c
            m_dir[ax] = float(np.clip(h_c / h_n, 0.0, 1.0)) if h_n > 1e-9 else 0.0

        b_cons = np.diag([g_min[i] if w_valid[i] else 0.0 for i in range(3)])
        svals = np.linalg.svd(b_cons, compute_uv=False)
        eff_rank = int(np.sum(svals > 0.05))

        b_vec_raw = np.asarray(m.mag_body_t, dtype=np.float64)
        b_valid = bool(m.mag_valid and np.all(np.isfinite(b_vec_raw)))
        b_use = b_vec_raw if b_valid else np.zeros(3, dtype=np.float64)
        mtq_torques = np.zeros((3, 3), dtype=np.float64)
        if b_valid:
            for j in range(3):
                e_j = np.zeros(3, dtype=np.float64)
                e_j[j] = 1.0
                mtq_torques[j] = np.cross(e_j, b_use) * self._m_lim

        return {
            "g_hat": g_hat,
            "g_min": g_min,
            "b_hat": b_hat,
            "b_bnd": b_bnd,
            "pos_cap": pos_cap,
            "neg_cap": neg_cap,
            "w_valid": w_valid,
            "b_valid": b_valid,
            "mtq_torques": mtq_torques,
            "m_dir": m_dir,
            "eff_rank": eff_rank,
            "cap_conf": cap_conf,
            "cap_valid": cap_valid,
            "cap_stale": stale,
            "rls_min_eig": min_rls_eig,
            "rls_max_cond": max_rls_cond,
            "rls_all_pd": all_rls_pd,
        }

    def _apply_ua_mag_law(
        self,
        theta_err: NDArray[Any],
        omega_err: NDArray[Any],
        omega_est: NDArray[Any],
        wheel_h_est: NDArray[Any],
        tau_base: NDArray[Any],
        dead_axis: NDArray[Any],
    ) -> NDArray[Any]:
        dt: Any = self._dt
        d_hat = dead_axis
        j_d = max(float(d_hat @ self._inertia @ d_hat), 1e-6)
        tau_mtq_typ = max(self._m_lim * 3.5e-5, 1e-7)
        a_brake = 0.30 * (tau_mtq_typ / j_d)

        theta_d = float(np.dot(theta_err, d_hat))
        omega_d = float(np.dot(omega_err, d_hat))
        theta_lin = 0.04
        omega_max_mag = min(0.015, math.sqrt(2.0 * a_brake * 0.6))
        omega_lin_edge = math.sqrt(2.0 * a_brake * theta_lin)

        if abs(theta_d) <= theta_lin:
            omega_des_d = -(omega_lin_edge / theta_lin) * theta_d
        else:
            omega_des_d = -math.copysign(
                min(omega_max_mag, math.sqrt(2.0 * a_brake * abs(theta_d))),
                theta_d,
            )

        k_d_mag = tau_mtq_typ / max(0.00018, 0.25 * omega_lin_edge)
        h_tot = (self._inertia @ omega_est + self._a_rw @ wheel_h_est).astype(dt, copy=False)
        gyro_ff_d = float(np.dot(np.cross(omega_est, h_tot), d_hat))
        tau_d_mag = float(
            np.clip(
                -k_d_mag * (omega_d - omega_des_d) + gyro_ff_d,
                -4.0 * tau_mtq_typ,
                4.0 * tau_mtq_typ,
            )
        )

        tau_out = tau_base.copy()
        tau_out = (tau_out - dt(np.dot(tau_out, d_hat)) * d_hat + dt(tau_d_mag) * d_hat).astype(
            dt, copy=False
        )
        return tau_out

    def _forward_actor(self, obs: NDArray[np.float64]) -> NDArray[np.float64]:
        if self.zero_residual:
            return np.zeros(3, dtype=np.float64)
        w = self._actor_w
        adt = self._actor_dt
        x = np.asarray(obs, dtype=adt)
        h1 = np.maximum(adt(0.0), x @ w["w1"].T + w["b1"])
        h2 = np.maximum(adt(0.0), h1 @ w["w2"].T + w["b2"])
        y = np.tanh(h2 @ w["w_mean"].T + w["b_mean"]).astype(np.float64)
        return np.clip(y, -1.0, 1.0)

    def step(self, measurements: DeployMeasurements, dt_s: float = 0.2) -> DeployCommands:
        """Execute one closed-loop control step from measurements -> actuator commands."""
        dt: Any = self._dt
        dt_f = max(float(dt_s), 1e-4)

        # 1. Guidance & Estimation
        q_ir, omega_ref_r = self._resolve_reference(measurements)
        est = self._step_mekf(measurements, dt_f)
        cap = self._step_rls(measurements, dt_f)

        q_est = est["q_est"]
        omega_est = est["omega_est"]
        gamma_obs = float(est["gamma_obs"])
        est_valid = bool(est["valid"])

        rw_speeds = np.asarray(measurements.rw_speed_rad_s, dtype=dt)
        wheel_h_est = (dt(self._rotor_j) * rw_speeds).astype(dt, copy=False)

        q_rb = _qcanon(_qmul(_qconj(q_ir, dt), q_est, dt), dt)
        rotvec_err = _qerr_rotvec(q_rb, dt)
        ang_err = float(2.0 * np.arccos(np.clip(abs(float(q_rb[0])), 0.0, 1.0)))
        omega_ref_b = (_qdcm(q_rb, dt).T @ omega_ref_r).astype(dt, copy=False)
        omega_err = (omega_est - omega_ref_b).astype(dt, copy=False)
        rate_err_norm = float(np.linalg.norm(omega_err))

        # 2. ESO + LQR Backbone
        if self._tau_c > 1e-6:
            dec = dt(math.exp(-dt_f / self._tau_c))
            c = dt(self._tau_c / dt_f) * (dt(1.0) - dec)
            tau_avg = (
                self._last_allocated_tau
                + (self._eso_expected_tau_lag - self._last_allocated_tau) * c
            ).astype(dt, copy=False)
            self._eso_expected_tau_lag = (
                self._last_allocated_tau
                + (self._eso_expected_tau_lag - self._last_allocated_tau) * dec
            ).astype(dt, copy=False)
        else:
            tau_avg = self._last_allocated_tau
            self._eso_expected_tau_lag = self._last_allocated_tau.copy()

        if not est_valid or not np.all(np.isfinite(omega_est)):
            self._eso_d_hat = (self._eso_d_hat * dt(math.exp(-0.5 * dt_f))).astype(dt, copy=False)
        elif not self._eso_initialized:
            self._eso_omega_hat = omega_est.copy()
            self._eso_d_hat = np.zeros(3, dtype=dt)
            self._eso_initialized = True
        elif gamma_obs < 0.35:
            self._eso_omega_hat = omega_est.copy()
            self._eso_d_hat = (self._eso_d_hat * dt(math.exp(-0.2 * dt_f))).astype(dt, copy=False)
        else:
            wo = 0.75
            beta1 = dt(2.0 * wo)
            beta2 = dt(wo * wo)
            err_eso = (omega_est - self._eso_omega_hat).astype(dt, copy=False)
            h_tot = (self._inertia @ self._eso_omega_hat + self._a_rw @ wheel_h_est).astype(
                dt, copy=False
            )
            gyro_e = np.cross(self._eso_omega_hat, h_tot).astype(dt, copy=False)
            domega_h = (
                self._inertia_inv @ (tau_avg - gyro_e + self._eso_d_hat) + beta1 * err_eso
            ).astype(dt, copy=False)
            dd_h = (beta2 * (self._inertia @ err_eso) - dt(0.02) * self._eso_d_hat).astype(
                dt, copy=False
            )
            self._eso_omega_hat = (self._eso_omega_hat + domega_h * dt(dt_f)).astype(dt, copy=False)
            self._eso_d_hat = np.clip(
                self._eso_d_hat + dd_h * dt(dt_f), dt(-self._eso_dist_lim), dt(self._eso_dist_lim)
            ).astype(dt, copy=False)
        d_hat = self._eso_d_hat.copy()

        kp_scale = float(np.clip(0.45 + 0.55 * gamma_obs, 0.45, 1.0))
        kd_scale = float(np.clip(0.85 + 0.15 * gamma_obs, 0.85, 1.0))
        kp_eff = (dt(kp_scale) * self._kp).astype(dt, copy=False)
        kd_eff = (dt(kd_scale) * self._kd).astype(dt, copy=False)
        tau_p = (-(kp_eff @ rotvec_err)).astype(dt, copy=False)
        w_des = np.linalg.solve(kd_eff, tau_p).astype(dt, copy=False)
        w_des_norm = float(np.linalg.norm(w_des))
        if w_des_norm > self._max_slew_rate:
            w_des = (w_des * dt(self._max_slew_rate / w_des_norm)).astype(dt, copy=False)
            tau_p = (kd_eff @ w_des).astype(dt, copy=False)
        tau_d = (-(kd_eff @ omega_err)).astype(dt, copy=False)
        h_tot_lqr = (self._inertia @ omega_est + self._a_rw @ wheel_h_est).astype(dt, copy=False)
        tau_ff = np.cross(omega_est, h_tot_lqr).astype(dt, copy=False)
        tau_lqr = (tau_p + tau_d + tau_ff).astype(dt, copy=False)
        tl_norm = float(np.linalg.norm(tau_lqr))
        if tl_norm > self._max_tau_req:
            tau_lqr = (tau_lqr * dt(self._max_tau_req / tl_norm)).astype(dt, copy=False)

        # Underactuated dead-wheel axis detection + latch
        detected_axis: NDArray[Any] | None = None
        if cap["cap_valid"]:
            eff_v = np.array(
                [
                    float(np.clip(cap["g_hat"][i], 0.0, 1.0)) if cap["w_valid"][i] else 0.0
                    for i in range(3)
                ],
                dtype=dt,
            )
            b_eff_d = (self._a_rw * eff_v[np.newaxis, :]).astype(dt, copy=False)
            u_m, s_v, _ = np.linalg.svd(b_eff_d, full_matrices=True)
            if s_v.size < 3 or float(s_v[2]) < 0.08:
                d_h = u_m[:, 2].astype(dt, copy=False)
                idx = int(np.argmax(np.abs(d_h)))
                if d_h[idx] < 0.0:
                    d_h = (-d_h).astype(dt, copy=False)
                detected_axis = (d_h / dt(max(float(np.linalg.norm(d_h)), 1e-12))).astype(
                    dt, copy=False
                )

        if detected_axis is not None:
            self._ua_count += 1
            self._ua_clear_count = 0
            if self._ua_axis_latched is not None or self._ua_count >= 5:
                self._ua_axis_latched = detected_axis
        else:
            self._ua_count = 0
            if self._ua_axis_latched is not None:
                self._ua_clear_count += 1
                if self._ua_clear_count >= 2:
                    self._ua_axis_latched = None
                    self._ua_clear_count = 0

        dead_axis = self._ua_axis_latched
        if dead_axis is not None:
            d_hat_eff = (d_hat - dt(np.dot(d_hat, dead_axis)) * dead_axis).astype(dt, copy=False)
            tau_base = self._apply_ua_mag_law(
                rotvec_err,
                omega_err,
                omega_est,
                wheel_h_est,
                (tau_lqr - d_hat_eff).astype(dt, copy=False),
                dead_axis,
            )
        else:
            tau_base = (tau_lqr - d_hat).astype(dt, copy=False)
        tb_norm = float(np.linalg.norm(tau_base))
        if tb_norm > self._max_tau_req:
            tau_base = (tau_base * dt(self._max_tau_req / tb_norm)).astype(dt, copy=False)

        # 3. Symptoms
        rw_v = measurements.rw_speed_valid
        rw_all_valid = bool(all(rw_v) and np.all(np.isfinite(rw_speeds)))
        if self._has_last_cmd and self._sym_prev_speed is not None and rw_all_valid:
            assert self._last_rw_cmd is not None
            u_c = np.clip(self._last_rw_cmd, dt(-self._tau_lim), dt(self._tau_lim)).astype(
                dt, copy=False
            )
            if cap["cap_valid"]:
                u_exp_t = np.array(
                    [dt(cap["g_hat"][i]) * u_c[i] + dt(cap["b_hat"][i]) for i in range(3)],
                    dtype=dt,
                )
            else:
                u_exp_t = u_c
            if self._tau_c > 1e-6:
                dec = dt(math.exp(-dt_f / self._tau_c))
                c = dt(self._tau_c / dt_f) * (dt(1.0) - dec)
                u_exp_avg = (u_exp_t + (self._sym_expected_tau_rw - u_exp_t) * c).astype(
                    dt, copy=False
                )
                self._sym_expected_tau_rw = (
                    u_exp_t + (self._sym_expected_tau_rw - u_exp_t) * dec
                ).astype(dt, copy=False)
            else:
                u_exp_avg = u_exp_t
                self._sym_expected_tau_rw = u_exp_t.copy()
            tau_exp_b = (self._a_rw @ u_exp_avg).astype(dt, copy=False)
            tau_meas_b = (
                self._a_rw @ (dt(-self._rotor_j) * (rw_speeds - self._sym_prev_speed) / dt(dt_f))
            ).astype(dt, copy=False)
            res_n = (np.abs(tau_exp_b - tau_meas_b) / dt(self._tau_lim)).astype(dt, copy=False)
            self._sym_resid_ema = (
                dt(0.75) * self._sym_resid_ema + dt(0.25) * np.clip(res_n, dt(0.0), dt(2.0))
            ).astype(dt, copy=False)
        if rw_all_valid:
            self._sym_prev_speed = rw_speeds.copy()

        if self._has_last_cmd:
            def_i = float(np.linalg.norm(self._last_tau_req - self._last_tau_alloc)) / self._tau_lim
            if math.isfinite(def_i):
                self._sym_deficit_ema = 0.75 * self._sym_deficit_ema + 0.25 * min(def_i, 3.0)
        max_res = float(np.max(self._sym_resid_ema))
        min_margin = float(np.min(cap["m_dir"])) if cap["cap_valid"] else 0.0
        dir_def = float(np.clip(1.0 - min_margin, 0.0, 1.0))
        deg_ind = max(dir_def, max_res)

        if est_valid and gamma_obs >= 0.5 and np.all(np.isfinite(d_hat)):
            self._sym_dist_ema = (dt(0.94) * self._sym_dist_ema + dt(0.06) * d_hat).astype(
                dt, copy=False
            )

        if cap["cap_valid"]:
            eff_n = np.array(
                [
                    float(np.clip(cap["g_hat"][i], 0.0, 1.0)) if cap["w_valid"][i] else 0.0
                    for i in range(3)
                ],
                dtype=np.float64,
            )
            sv_nom = np.linalg.svd(np.diag(eff_n), compute_uv=False)
            min_nom_sv = float(sv_nom[-1])
        else:
            min_nom_sv = 0.0

        inc_dist = bool(0.025 < ang_err < 0.35 and rate_err_norm < 0.06)
        mtq_caps = [0.0, 0.0, 0.0]
        if cap["cap_valid"]:
            ax_m = []
            for i in range(3):
                if not cap["w_valid"][i]:
                    ax_m.append(-1.0)
                    continue
                mc_i = sum(abs(float(cap["mtq_torques"][j, i])) for j in range(3) if cap["b_valid"])
                mtq_caps[i] = mc_i
                tau_n_i = self._tau_lim * float(np.clip(cap["g_hat"][i], 0.0, 1.0))
                d_i = float(self._sym_dist_ema[i]) if inc_dist else 0.0
                ax_m.append((tau_n_i - abs(float(cap["b_hat"][i]) + d_i) + mc_i) / self._tau_lim)
            min_tm = float(np.clip(min(ax_m), -1.0, 1.0))
        else:
            min_tm = -1.0

        est_ok_mom = bool(
            rw_all_valid
            and est_valid
            and gamma_obs >= 0.70
            and np.all(np.isfinite(q_est))
            and np.all(np.isfinite(omega_est))
        )
        if est_ok_mom:
            h_tot_b = (self._inertia @ omega_est + self._a_rw @ wheel_h_est).astype(dt, copy=False)
            h_tot_i = (_qdcm(q_est, dt) @ h_tot_b).astype(dt, copy=False)
            t_n = float(measurements.time_s)
            if self._sym_h_tot_hist and (t_n - self._sym_h_tot_hist[-1][0]) > 2.0:
                self._sym_h_tot_hist.clear()
            self._sym_h_tot_hist.append((t_n, h_tot_i))
            while len(self._sym_h_tot_hist) > 2 and (t_n - self._sym_h_tot_hist[1][0]) >= 10.0:
                self._sym_h_tot_hist.popleft()
            span_s = t_n - self._sym_h_tot_hist[0][0]
            if span_s >= 8.0 and ang_err < 0.35 and rate_err_norm < 0.04:
                tau_ext_i = (h_tot_i - self._sym_h_tot_hist[0][1]) / dt(span_s)
                tau_ext_b = (_qdcm(q_est, dt).T @ tau_ext_i).astype(dt, copy=False)
                self._sym_h_dot_ext_ema = (
                    dt(0.85) * self._sym_h_dot_ext_ema + dt(0.15) * tau_ext_b
                ).astype(dt, copy=False)
            else:
                self._sym_h_dot_ext_ema = (dt(0.95) * self._sym_h_dot_ext_ema).astype(
                    dt, copy=False
                )
        else:
            self._sym_h_tot_hist.clear()
            self._sym_h_dot_ext_ema = (dt(0.95) * self._sym_h_dot_ext_ema).astype(dt, copy=False)

        if rw_all_valid:
            m_m = []
            for i in range(3):
                h_i = float(wheel_h_est[i])
                sh = 1.0 if h_i >= 0.0 else -1.0
                drift_o = max(0.0, sh * float(self._sym_h_dot_ext_ema[i]) - max(mtq_caps[i], 0.002))
                m_m.append((self._h_lim - (abs(h_i) + drift_o * 35.0)) / self._h_lim)
            min_mm = float(np.clip(min(m_m), -1.0, 1.0))
        else:
            min_mm = -1.0

        wall_def = 0.0
        if self._has_last_cmd and cap["cap_valid"]:
            for i in range(3):
                h_i = self._rotor_j * float(rw_speeds[i]) if rw_v[i] else 0.0
                if abs(h_i) >= 0.96 * self._h_lim:
                    ri = float(self._last_tau_req[i])
                    ai = float(self._last_tau_alloc[i])
                    if h_i > 0.0 and ri < -0.004:
                        wall_def = max(wall_def, max(0.0, ai - ri) / self._tau_lim)
                    elif h_i < 0.0 and ri > 0.004:
                        wall_def = max(wall_def, max(0.0, ri - ai) / self._tau_lim)
        if math.isfinite(wall_def):
            self._sym_wall_deficit_ema = 0.75 * self._sym_wall_deficit_ema + 0.25 * min(
                wall_def, 3.0
            )

        s_comb = float(np.clip((0.20 - min(min_tm, min_mm)) / 0.35, 0.0, 1.0))
        s_sv = float(np.clip((0.12 - min_nom_sv) / 0.08, 0.0, 1.0))
        s_wall = float(np.clip(self._sym_wall_deficit_ema / 0.25, 0.0, 1.0))
        self._sym_infeas_score_ema = 0.96 * self._sym_infeas_score_ema + 0.04 * float(
            np.clip(max(s_comb, s_sv, 0.65 * s_wall), 0.0, 1.0)
        )
        infeas_score = float(np.clip(self._sym_infeas_score_ema, 0.0, 1.0))

        # 4. 30-dim Observation & Actor MLP
        b_meas = (
            np.asarray(measurements.mag_body_t, dtype=np.float64)
            if measurements.mag_valid
            else np.zeros(3, dtype=np.float64)
        )
        att_std_rms = float(np.sqrt(np.mean(np.square(est["att_std"].astype(np.float64)))))
        obs = np.concatenate(
            [
                np.clip(rotvec_err.astype(np.float64) / 0.5, -3.0, 3.0),
                np.clip(omega_err.astype(np.float64) / 0.05, -3.0, 3.0),
                np.clip(tau_base.astype(np.float64) / self._tau_lim, -3.0, 3.0),
                np.clip(
                    self._prev_tau_rl_gated.astype(np.float64) / self._action_scale_nm, -2.0, 2.0
                ),
                np.clip(wheel_h_est.astype(np.float64) / self._h_lim, -1.2, 1.2),
                np.clip(b_meas / 5.0e-5, -2.0, 2.0),
                np.clip(cap["m_dir"], 0.0, 1.0) if cap["cap_valid"] else np.zeros(3),
                np.clip(cap["g_hat"], 0.0, 1.25) if cap["cap_valid"] else np.zeros(3),
                np.array([float(np.clip(gamma_obs, 0.0, 1.0)), cap["cap_conf"]]),
                np.clip(self._sym_resid_ema.astype(np.float64), 0.0, 2.0),
                np.array([float(np.clip(att_std_rms / 0.02, 0.0, 3.0))]),
            ]
        )
        obs = np.where(np.isfinite(obs), obs, 0.0)
        raw_action = self._forward_actor(obs)

        # 5. Supervisor M0-M4
        hard_unsafe = (
            (not est_valid)
            or (gamma_obs < 0.25)
            or (est["data_age_s"] > 15.0)
            or (not cap["cap_valid"])
            or cap["cap_stale"]
            or (cap["eff_rank"] == 0)
            or (not bool(np.all(np.isfinite(raw_action))))
        )
        if hard_unsafe:
            self._sup_mode = 3
            self._sup_healthy = 0
            self._sup_recovery_hold = 0
            rl_permitted = False
            mode_trust = 0.0
            score_out = infeas_score
        else:
            fast_c = (min_nom_sv < 0.08) or (min_tm < -0.005)
            mom_c = min_mm < -0.01
            wall_c = self._sym_wall_deficit_ema > 0.08
            self._sup_infeasible_cnt = (
                (self._sup_infeasible_cnt + 1) if fast_c else max(0, self._sup_infeasible_cnt - 1)
            )
            self._sup_mom_infeasible_cnt = (
                (self._sup_mom_infeasible_cnt + 1)
                if mom_c
                else max(0, self._sup_mom_infeasible_cnt - 1)
            )
            self._sup_wall_infeasible_cnt = (
                (self._sup_wall_infeasible_cnt + 1)
                if wall_c
                else max(0, self._sup_wall_infeasible_cnt - 1)
            )
            if (
                self._sup_infeasible_cnt >= 15
                or self._sup_mom_infeasible_cnt >= 25
                or self._sup_wall_infeasible_cnt >= 130
            ):
                self._sup_infeasible_latched = True
            elif (
                self._sup_infeasible_cnt == 0
                and self._sup_mom_infeasible_cnt == 0
                and self._sup_wall_infeasible_cnt == 0
            ):
                self._sup_infeasible_latched = False
            prog = max(
                self._sup_infeasible_cnt / 15.0,
                self._sup_mom_infeasible_cnt / 25.0,
                self._sup_wall_infeasible_cnt / 130.0,
            )
            score_out = (
                1.0
                if self._sup_infeasible_latched
                else float(np.clip(max(infeas_score, prog), 0.0, 1.0))
            )

            if self._sup_infeasible_latched:
                self._sup_mode = 3
                self._sup_healthy = 0
                self._sup_recovery_hold = 0
                rl_permitted = False
                mode_trust = 0.0
            else:
                contr = max_res > 0.45 and cap["cap_conf"] < 0.25
                self._sup_contradict = (
                    (self._sup_contradict + 1) if contr else max(0, self._sup_contradict - 1)
                )
                if self._sup_contradict >= 10:
                    self._sup_mode = 3
                    self._sup_healthy = 0
                    self._sup_recovery_hold = 0
                    rl_permitted = False
                    mode_trust = 0.0
                else:
                    susp = (deg_ind > 0.15) or (gamma_obs < 0.75)
                    conf = (deg_ind > 0.25) and (cap["cap_conf"] >= 0.35)
                    clr = (deg_ind < 0.08) and (gamma_obs >= 0.65)
                    if self._sup_mode == 3:
                        if gamma_obs >= 0.65:
                            self._sup_healthy += 1
                            if self._sup_healthy >= 10:
                                self._sup_mode = 4
                                self._sup_recovery_hold = 0
                                self._sup_healthy = 0
                        else:
                            self._sup_healthy = 0
                    elif self._sup_mode == 0:
                        if susp:
                            self._sup_suspect += 1
                            if self._sup_suspect >= 3:
                                self._sup_mode = 1
                                self._sup_suspect = 0
                                self._sup_confirm = 0
                        else:
                            self._sup_suspect = 0
                    elif self._sup_mode == 1:
                        if conf:
                            self._sup_confirm += 1
                            self._sup_healthy = 0
                            if self._sup_confirm >= 8:
                                self._sup_mode = 2
                                self._sup_confirm = 0
                        elif clr:
                            self._sup_healthy += 1
                            self._sup_confirm = 0
                            if self._sup_healthy >= 15:
                                self._sup_mode = 4
                                self._sup_recovery_hold = 0
                                self._sup_healthy = 0
                        else:
                            self._sup_confirm = max(0, self._sup_confirm - 1)
                            self._sup_healthy = 0
                    elif self._sup_mode == 2:
                        if clr:
                            self._sup_healthy += 1
                            if self._sup_healthy >= 15:
                                self._sup_mode = 4
                                self._sup_recovery_hold = 0
                                self._sup_healthy = 0
                        else:
                            self._sup_healthy = 0
                    elif self._sup_mode == 4:
                        if susp:
                            self._sup_suspect += 1
                            self._sup_recovery_hold = 0
                            if self._sup_suspect >= 3:
                                self._sup_mode = 1
                                self._sup_suspect = 0
                        else:
                            self._sup_suspect = 0
                            self._sup_recovery_hold += 1
                            if self._sup_recovery_hold >= 15:
                                self._sup_mode = 0
                                self._sup_recovery_hold = 0
                    rl_permitted = self._sup_mode != 3
                    mode_trust = MODE_TRUST_MAP[self._sup_mode]

        # 6. Deterministic Authority Gate
        tau_rl_raw = (raw_action * self._action_scale_nm).astype(np.float64)
        if self._sup_mode == 3 or not rl_permitted:
            self._alpha_filtered = 0.0
            rho = 0.0
            alpha = 0.0
            tau_rl_gated = np.zeros(3, dtype=np.float64)
        else:
            att_ex = max(0.0, abs(ang_err) - 0.0035)
            rate_ex = max(0.0, abs(rate_err_norm) - 0.0012)
            res_ex = max(0.0, max_res - 0.045)
            sc = att_ex / 0.08 + rate_ex / 0.015 + res_ex / 0.35
            rho = float(np.clip((sc - 0.06) / 0.94, 0.0, 1.0))

            t_obs = float(np.clip(gamma_obs, 0.0, 1.0))
            t_cap = cap["cap_conf"]
            t_cov = math.exp(-max(0.0, att_std_rms - 0.004) / 0.03)
            rate_nrm = float(np.linalg.norm(omega_est.astype(np.float64)))
            t_ood = math.exp(-max(0.0, rate_nrm - 0.12) / 0.15)
            a_tgt = float(np.clip(mode_trust * min(t_obs, t_cov) * t_cap * t_ood, 0.0, 1.0))

            if a_tgt <= 0.0:
                self._alpha_filtered = 0.0
            elif a_tgt < self._alpha_filtered:
                self._alpha_filtered = max(a_tgt, self._alpha_filtered - 2.5 * dt_f)
            else:
                self._alpha_filtered = min(a_tgt, self._alpha_filtered + 0.35 * dt_f)
            alpha = float(np.clip(self._alpha_filtered, 0.0, 1.0))

            g_vec = np.clip(cap["m_dir"], 0.0, 1.0)
            r_n = float(np.linalg.norm(tau_rl_raw))
            max_res_nm = self._action_scale_nm
            r_bnd = tau_rl_raw * (max_res_nm / r_n) if r_n > max_res_nm else tau_rl_raw.copy()
            tau_rl_gated = rho * alpha * (g_vec * r_bnd)
            g_n = float(np.linalg.norm(tau_rl_gated))
            if g_n > max_res_nm:
                tau_rl_gated = tau_rl_gated * (max_res_nm / g_n)

        # 7. Torque combination + Capability-Aware Allocator
        tau_req = (tau_base + np.asarray(tau_rl_gated, dtype=dt)).astype(dt, copy=False)
        req_n = float(np.linalg.norm(tau_req))
        if req_n > self._max_tau_req:
            tau_req = (tau_req * dt(self._max_tau_req / req_n)).astype(dt, copy=False)

        b_body = np.asarray(b_meas, dtype=dt)
        b_norm2 = float(np.dot(b_body, b_body))

        eff_a = np.ones(3, dtype=dt)
        bias_b = np.zeros(3, dtype=dt)
        u_min = np.full(3, -self._tau_lim, dtype=dt)
        u_max = np.full(3, self._tau_lim, dtype=dt)
        if cap["cap_valid"]:
            for i in range(3):
                if not cap["w_valid"][i]:
                    eff_a[i] = dt(0.0)
                    u_min[i] = dt(0.0)
                    u_max[i] = dt(0.0)
                    continue
                gi = float(np.clip(cap["g_hat"][i], 0.0, 1.5))
                eff_a[i] = dt(gi)
                if gi < 1e-3:
                    u_min[i] = dt(0.0)
                    u_max[i] = dt(0.0)
                else:
                    u_max[i] = dt(min(self._tau_lim, max(0.0, cap["pos_cap"][i] / gi)))
                    u_min[i] = dt(max(-self._tau_lim, -max(0.0, cap["neg_cap"][i] / gi)))
                bias_b[i] = dt(cap["b_hat"][i])
        b_eff_a = (self._a_rw * eff_a[np.newaxis, :]).astype(dt, copy=False)

        if dead_axis is not None and b_norm2 > 1e-12 and np.all(np.isfinite(b_body)):
            g_d = np.cross(b_body, dead_axis).astype(dt, copy=False)
            g_n2 = float(np.dot(g_d, g_d))
            m_des = (
                (dt(np.dot(tau_req, dead_axis) / g_n2) * g_d).astype(dt, copy=False)
                if g_n2 > 1e-14
                else np.zeros(3, dtype=dt)
            )
            h_b = (self._a_rw @ wheel_h_est).astype(dt, copy=False)
            h_hl = (h_b - dt(np.dot(h_b, dead_axis)) * dead_axis).astype(dt, copy=False)
            m_unl = (dt(2.0 * 0.004) * np.cross(h_hl, b_body) / dt(b_norm2)).astype(dt, copy=False)
            if g_n2 > 1e-14:
                gh = (g_d / dt(math.sqrt(g_n2))).astype(dt, copy=False)
                m_unl = (m_unl - dt(np.dot(m_unl, gh)) * gh).astype(dt, copy=False)
            m_des = (m_des + m_unl).astype(dt, copy=False)
            a_mtq_eff = np.eye(3, dtype=dt) if cap["b_valid"] else np.zeros((3, 3), dtype=dt)
            m_cmd = np.clip(
                (np.linalg.pinv(a_mtq_eff) @ m_des).astype(dt, copy=False),
                dt(-self._m_lim),
                dt(self._m_lim),
            ).astype(dt, copy=False)
            tau_mtq = np.cross(self._a_mtq @ m_cmd, b_body).astype(dt, copy=False)
            u_rw = _solve_box_lsq(
                b_eff_a,
                (tau_req - bias_b - tau_mtq).astype(dt, copy=False),
                u_min,
                u_max,
                reg=1e-6,
                max_iters=30,
                dt=dt,
            )
            tau_rw = (b_eff_a @ u_rw + bias_b).astype(dt, copy=False)
        else:
            u_rw = _solve_box_lsq(
                b_eff_a,
                (tau_req - bias_b).astype(dt, copy=False),
                u_min,
                u_max,
                reg=1e-6,
                max_iters=30,
                dt=dt,
            )
            tau_rw = (b_eff_a @ u_rw + bias_b).astype(dt, copy=False)
            m_cmd = np.zeros(3, dtype=dt)
            if b_norm2 > 1e-12 and np.all(np.isfinite(b_body)):
                m_des = np.zeros(3, dtype=dt)
                tau_def = (tau_req - tau_rw).astype(dt, copy=False)
                if float(np.linalg.norm(tau_def)) > 1e-7:
                    m_des = (m_des + np.cross(b_body, tau_def) / dt(b_norm2)).astype(dt, copy=False)
                m_des = (
                    m_des + dt(0.004) * np.cross(self._a_rw @ wheel_h_est, b_body) / dt(b_norm2)
                ).astype(dt, copy=False)
                a_mtq_eff = np.eye(3, dtype=dt) if cap["b_valid"] else np.zeros((3, 3), dtype=dt)
                m_cmd = _solve_box_lsq(
                    a_mtq_eff,
                    m_des,
                    np.full(3, -self._m_lim, dtype=dt),
                    np.full(3, self._m_lim, dtype=dt),
                    reg=1e-8,
                    max_iters=15,
                    dt=dt,
                )
            tau_mtq = np.cross(self._a_mtq @ m_cmd, b_body).astype(dt, copy=False)

        tau_total = (tau_rw + tau_mtq).astype(dt, copy=False)
        self._last_rw_cmd = u_rw.copy()
        self._last_tau_req = tau_req.copy()
        self._last_tau_alloc = tau_total.copy()
        self._has_last_cmd = True
        self._last_allocated_tau = tau_total.copy()
        self._prev_tau_rl_gated = np.asarray(tau_rl_gated, dtype=dt)

        return DeployCommands(
            rw_torque_cmd_nm=np.asarray(u_rw, dtype=np.float64),
            mtq_dipole_cmd_am2=np.asarray(m_cmd, dtype=np.float64),
            tau_request_nm=np.asarray(tau_req, dtype=np.float64),
            tau_allocated_nm=np.asarray(tau_total, dtype=np.float64),
            tau_base_nm=np.asarray(tau_base, dtype=np.float64),
            tau_rl_raw_nm=tau_rl_raw,
            tau_rl_gated_nm=np.asarray(tau_rl_gated, dtype=np.float64),
            mode=MODE_NAMES[self._sup_mode],
            mode_code=self._sup_mode,
            authority_infeasible=bool(self._sup_infeasible_latched),
            rl_enabled=bool(alpha > 1e-9 and rho > 1e-9 and not self.zero_residual),
            rho=float(rho),
            alpha=float(alpha),
            gamma_obs=gamma_obs,
            cap_confidence=float(cap["cap_conf"]),
            infeasibility_score=score_out,
            diagnostics={
                "mekf_min_eig": est["mekf_min_eig"],
                "mekf_cond": est["mekf_cond"],
                "mekf_asym": est["mekf_asym"],
                "mekf_is_pd": est["mekf_is_pd"],
                "rls_min_eig": cap["rls_min_eig"],
                "rls_max_cond": cap["rls_max_cond"],
                "rls_all_pd": cap["rls_all_pd"],
                "att_err_deg": float(np.rad2deg(ang_err)),
            },
        )
