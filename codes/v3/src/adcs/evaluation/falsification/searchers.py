"""Resumable deterministic falsification searchers, coverage, and Subset Simulation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

import numpy as np
from scipy.stats.qmc import Sobol

from adcs.evaluation.falsification.cache import load_checkpoint, save_checkpoint_atomic
from adcs.evaluation.falsification.severity import (
    clopper_pearson_ci,
    clopper_pearson_upper,
)
from adcs.interfaces.types import FloatArray


def reflect_unit_cube(x: FloatArray) -> FloatArray:
    """Symmetric triangle-wave reflection mapping R^n into [0, 1]^n."""
    arr = np.asarray(x, dtype=np.float64)
    mod2 = np.mod(arr, 2.0)
    return np.where(mod2 <= 1.0, mod2, 2.0 - mod2)


@dataclass(frozen=True)
class EvalPointResult:
    """Standardized evaluation result returned by any batch falsification evaluator."""

    u: tuple[float, ...]
    sample_seed: int
    search_score: float
    severity: float
    is_controllable: bool
    is_boundary: bool
    is_infeasible: bool
    is_failure: bool
    is_degraded: bool
    oracle_label: str
    oracle_margin: float
    payload: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "u": list(self.u),
            "sample_seed": int(self.sample_seed),
            "search_score": float(self.search_score),
            "severity": float(self.severity),
            "is_controllable": bool(self.is_controllable),
            "is_boundary": bool(self.is_boundary),
            "is_infeasible": bool(self.is_infeasible),
            "is_failure": bool(self.is_failure),
            "is_degraded": bool(self.is_degraded),
            "oracle_label": str(self.oracle_label),
            "oracle_margin": float(self.oracle_margin),
            "payload": self.payload,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvalPointResult:
        return cls(
            u=tuple(float(v) for v in data["u"]),
            sample_seed=int(data["sample_seed"]),
            search_score=float(data["search_score"]),
            severity=float(data["severity"]),
            is_controllable=bool(data["is_controllable"]),
            is_boundary=bool(data["is_boundary"]),
            is_infeasible=bool(data["is_infeasible"]),
            is_failure=bool(data["is_failure"]),
            is_degraded=bool(data["is_degraded"]),
            oracle_label=str(data["oracle_label"]),
            oracle_margin=float(data["oracle_margin"]),
            payload=dict(data.get("payload", {})),
        )


class BatchEvaluatorProtocol(Protocol):
    """Abstract batch evaluation interface supporting synthetic tests & real ADCS episodes."""

    def evaluate_batch(
        self,
        u_batch: FloatArray,
        seed_batch: np.ndarray,
        *,
        simulate_non_controllable: bool,
    ) -> list[EvalPointResult]: ...


@dataclass(frozen=True)
class CoverageEstimate:
    """Importance-weighted controllable-space recovered volume fraction with 95% CI."""

    n_total: int
    n_controllable: int
    n_recovered_safe: int
    controllable_volume_frac: float
    recovered_coverage_frac: float
    ci_low: float
    ci_high: float
    effective_sample_size: float
    weighting_mode: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_total": self.n_total,
            "n_controllable": self.n_controllable,
            "n_recovered_safe": self.n_recovered_safe,
            "controllable_volume_frac": self.controllable_volume_frac,
            "recovered_coverage_frac": self.recovered_coverage_frac,
            "ci_low": self.ci_low,
            "ci_high": self.ci_high,
            "effective_sample_size": self.effective_sample_size,
            "weighting_mode": self.weighting_mode,
        }


def compute_controllable_coverage(
    is_controllable: np.ndarray,
    is_recovered_safe: np.ndarray,
    weights: np.ndarray | None = None,
    *,
    n_boot: int = 2000,
    seed: int = 0,
) -> CoverageEstimate:
    """Estimate recovered controllable-space volume fraction `V_safe / V_ctrl`."""
    ctrl = np.asarray(is_controllable, dtype=bool)
    safe = np.asarray(is_recovered_safe, dtype=bool)
    if ctrl.shape != safe.shape:
        raise ValueError("is_controllable and is_recovered_safe must share identical shapes.")
    n = int(len(ctrl))
    if n == 0:
        return CoverageEstimate(0, 0, 0, 0.0, 0.0, 0.0, 1.0, 0.0, "empty")

    if weights is None:
        w = np.ones(n, dtype=np.float64)
        mode = "uniform"
    else:
        w = np.asarray(weights, dtype=np.float64)
        if w.shape != ctrl.shape or np.any(w < 0.0) or not np.all(np.isfinite(w)):
            raise ValueError("Importance weights must be finite and non-negative.")
        mode = "importance_weighted"

    w_sum = float(np.sum(w))
    w_ctrl = w * ctrl.astype(np.float64)
    w_ctrl_sum = float(np.sum(w_ctrl))
    v_ctrl = w_ctrl_sum / max(w_sum, 1e-12)
    n_ctrl = int(np.sum(ctrl))
    n_safe = int(np.sum(ctrl & safe))

    if n_ctrl == 0 or w_ctrl_sum <= 1e-15:
        return CoverageEstimate(n, n_ctrl, n_safe, v_ctrl, 0.0, 0.0, 1.0, 0.0, mode)

    safe_num = float(np.sum(w_ctrl * safe.astype(np.float64)))
    cov_hat = float(np.clip(safe_num / w_ctrl_sum, 0.0, 1.0))
    n_eff = float((w_ctrl_sum**2) / max(float(np.sum(w_ctrl**2)), 1e-15))

    if weights is None:
        ci_low, ci_high = clopper_pearson_ci(n_safe, n_ctrl, alpha=0.05)
    else:
        rng = np.random.default_rng(seed)
        w_c = w[ctrl]
        y_c = safe[ctrl].astype(np.float64)
        boot_idx = rng.integers(0, n_ctrl, size=(n_boot, n_ctrl))
        wb = w_c[boot_idx]
        yb = y_c[boot_idx]
        denom = np.maximum(np.sum(wb, axis=1), 1e-15)
        boot_cov = np.sum(wb * yb, axis=1) / denom
        ci_low = float(np.clip(np.percentile(boot_cov, 2.5), 0.0, 1.0))
        ci_high = float(np.clip(np.percentile(boot_cov, 97.5), 0.0, 1.0))

    return CoverageEstimate(
        n_total=n,
        n_controllable=n_ctrl,
        n_recovered_safe=n_safe,
        controllable_volume_frac=float(v_ctrl),
        recovered_coverage_frac=cov_hat,
        ci_low=ci_low,
        ci_high=ci_high,
        effective_sample_size=n_eff,
        weighting_mode=mode,
    )


@dataclass(frozen=True)
class RareEventEstimate:
    """Rare-event failure probability estimate (`P(LoC)` & `P(LoC | controllable)`)."""

    p_fail_uncond: float
    p_fail_cond_ctrl: float
    ci_low_cond: float
    ci_high_cond: float
    ub95_cond: float
    cov_total: float
    p_ctrl_level0: float
    levels_run: int
    level_thresholds: tuple[float, ...]
    level_probs: tuple[float, ...]
    level_gamma_corr: tuple[float, ...]
    reached_failure_threshold: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "p_fail_uncond": self.p_fail_uncond,
            "p_fail_cond_ctrl": self.p_fail_cond_ctrl,
            "ci_low_cond": self.ci_low_cond,
            "ci_high_cond": self.ci_high_cond,
            "ub95_cond": self.ub95_cond,
            "cov_total": self.cov_total,
            "p_ctrl_level0": self.p_ctrl_level0,
            "levels_run": self.levels_run,
            "level_thresholds": list(self.level_thresholds),
            "level_probs": list(self.level_probs),
            "level_gamma_corr": list(self.level_gamma_corr),
            "reached_failure_threshold": self.reached_failure_threshold,
        }


@dataclass(frozen=True)
class SearcherResult:
    """Aggregated result produced by any falsification searcher."""

    searcher_name: str
    records: list[EvalPointResult]
    n_total_evals: int
    n_ctrl_evals: int
    n_boundary_evals: int
    n_infeasible_evals: int
    n_ctrl_failures: int
    n_ctrl_degraded: int
    failures_per_1000_ctrl: float
    degraded_per_1000_ctrl: float
    max_severity_ctrl: float
    coverage_estimate: CoverageEstimate | None
    rare_event_estimate: RareEventEstimate | None
    extra: dict[str, Any]


def _summarize_records(
    *,
    searcher_name: str,
    records: list[EvalPointResult],
    coverage_estimate: CoverageEstimate | None = None,
    rare_event_estimate: RareEventEstimate | None = None,
    extra: dict[str, Any] | None = None,
) -> SearcherResult:
    ctrl_recs = [r for r in records if r.is_controllable]
    bnd_recs = [r for r in records if r.is_boundary]
    inf_recs = [r for r in records if r.is_infeasible]
    n_ctrl = len(ctrl_recs)
    n_fail = sum(1 for r in ctrl_recs if r.is_failure)
    n_deg = sum(1 for r in ctrl_recs if r.is_degraded)
    max_sev = max((r.severity for r in ctrl_recs), default=0.0)
    scale = 1000.0 / n_ctrl if n_ctrl > 0 else 0.0
    return SearcherResult(
        searcher_name=searcher_name,
        records=records,
        n_total_evals=len(records),
        n_ctrl_evals=n_ctrl,
        n_boundary_evals=len(bnd_recs),
        n_infeasible_evals=len(inf_recs),
        n_ctrl_failures=n_fail,
        n_ctrl_degraded=n_deg,
        failures_per_1000_ctrl=n_fail * scale,
        degraded_per_1000_ctrl=n_deg * scale,
        max_severity_ctrl=float(max_sev),
        coverage_estimate=coverage_estimate,
        rare_event_estimate=rare_event_estimate,
        extra={} if extra is None else dict(extra),
    )


def _generate_seed_sequence(n: int, *, seed: int, seed_range: tuple[int, int]) -> np.ndarray:
    lo, hi = int(seed_range[0]), int(seed_range[1])
    span = hi - lo + 1
    if span <= 0:
        raise ValueError(f"Invalid seed_range {seed_range!r}")
    return np.array([lo + ((seed - lo + i) % span) for i in range(n)], dtype=np.int64)


class SobolRandomSearcher:
    """Scrambled Sobol QMC or uniform random baseline searcher with exact resume."""

    def __init__(
        self,
        *,
        dim: int,
        n_samples: int,
        seed: int,
        seed_range: tuple[int, int],
        method: Literal["sobol", "random"] = "sobol",
        batch_size: int = 32,
        simulate_non_controllable: bool = True,
        checkpoint_path: str | Path | None = None,
        searcher_name: str | None = None,
    ) -> None:
        self.dim = int(dim)
        self.n_samples = int(n_samples)
        self.seed = int(seed)
        self.seed_range = (int(seed_range[0]), int(seed_range[1]))
        self.method = method
        self.batch_size = max(1, int(batch_size))
        self.simulate_non_controllable = bool(simulate_non_controllable)
        self.checkpoint_path = None if checkpoint_path is None else Path(checkpoint_path)
        self.searcher_name = searcher_name or f"{method}_baseline"

    def _build_design(self) -> tuple[FloatArray, np.ndarray]:
        rng = np.random.default_rng(self.seed)
        if self.method == "sobol":
            m = max(1, int(np.ceil(np.log2(max(2, self.n_samples)))))
            sampler = Sobol(d=self.dim, scramble=True, rng=rng)
            u_mat = np.asarray(sampler.random_base2(m)[: self.n_samples], dtype=np.float64)
        elif self.method == "random":
            u_mat = rng.random((self.n_samples, self.dim), dtype=np.float64)
        else:
            raise ValueError(f"Unsupported method {self.method!r}")
        seeds = _generate_seed_sequence(self.n_samples, seed=self.seed, seed_range=self.seed_range)
        return u_mat, seeds

    def run(
        self,
        evaluator: BatchEvaluatorProtocol,
        *,
        max_batches: int | None = None,
    ) -> SearcherResult:
        u_mat, seeds = self._build_design()
        start_idx = 0
        records: list[EvalPointResult] = []
        if self.checkpoint_path is not None:
            ckpt = load_checkpoint(self.checkpoint_path)
            if ckpt is not None:
                start_idx = int(ckpt["next_idx"])
                records = [EvalPointResult.from_dict(r) for r in ckpt["records"]]

        batches_done = 0
        while start_idx < self.n_samples:
            if max_batches is not None and batches_done >= max_batches:
                break
            end_idx = min(self.n_samples, start_idx + self.batch_size)
            batch_res = evaluator.evaluate_batch(
                u_mat[start_idx:end_idx],
                seeds[start_idx:end_idx],
                simulate_non_controllable=self.simulate_non_controllable,
            )
            records.extend(batch_res)
            start_idx = end_idx
            batches_done += 1
            if self.checkpoint_path is not None:
                save_checkpoint_atomic(
                    self.checkpoint_path,
                    {
                        "searcher": self.searcher_name,
                        "next_idx": start_idx,
                        "records": [r.to_dict() for r in records],
                    },
                )

        ctrl = np.array([r.is_controllable for r in records], dtype=bool)
        rec_safe = np.array([(not r.is_failure) for r in records], dtype=bool)
        cov = compute_controllable_coverage(ctrl, rec_safe, weights=None, seed=self.seed)
        n_ctrl = int(np.sum(ctrl))
        n_fail = sum(1 for r in records if r.is_controllable and r.is_failure)
        ci_low, ci_high = clopper_pearson_ci(n_fail, n_ctrl)
        ub95 = clopper_pearson_upper(n_fail, n_ctrl)
        p_fail_ctrl = float(n_fail / n_ctrl) if n_ctrl > 0 else 0.0
        p_ctrl = float(n_ctrl / len(records)) if len(records) > 0 else 0.0
        rare = RareEventEstimate(
            p_fail_uncond=p_fail_ctrl * p_ctrl,
            p_fail_cond_ctrl=p_fail_ctrl,
            ci_low_cond=ci_low,
            ci_high_cond=ci_high,
            ub95_cond=ub95,
            cov_total=0.0,
            p_ctrl_level0=p_ctrl,
            levels_run=1,
            level_thresholds=(1.0,),
            level_probs=(p_fail_ctrl * p_ctrl,),
            level_gamma_corr=(0.0,),
            reached_failure_threshold=(n_fail > 0),
        )
        return _summarize_records(
            searcher_name=self.searcher_name,
            records=records,
            coverage_estimate=cov,
            rare_event_estimate=rare,
            extra={"completed": start_idx >= self.n_samples, "method": self.method},
        )


class CMAESSearcher:
    """Resumable Hansen (mu, lambda) CMA-ES maximizing `search_score` on [0, 1]^dim."""

    def __init__(
        self,
        *,
        dim: int,
        budget: int,
        seed: int,
        seed_range: tuple[int, int],
        pop_size: int = 12,
        sigma0: float = 0.25,
        simulate_non_controllable: bool = False,
        checkpoint_path: str | Path | None = None,
        searcher_name: str = "cma_es",
    ) -> None:
        self.dim = int(dim)
        self.budget = int(budget)
        self.seed = int(seed)
        self.seed_range = (int(seed_range[0]), int(seed_range[1]))
        self.pop_size = max(6, int(pop_size))
        self.sigma0 = float(sigma0)
        self.simulate_non_controllable = bool(simulate_non_controllable)
        self.checkpoint_path = None if checkpoint_path is None else Path(checkpoint_path)
        self.searcher_name = searcher_name

    def _init_cma_state(
        self,
        mean: FloatArray,
        sigma: float,
        restart_id: int,
    ) -> dict[str, Any]:
        lam = self.pop_size
        mu = max(2, lam // 2)
        raw_w = np.log(mu + 0.5) - np.log(np.arange(1, mu + 1, dtype=np.float64))
        w = raw_w / np.sum(raw_w)
        mu_eff = float(1.0 / np.sum(w**2))
        n = float(self.dim)
        cs = (mu_eff + 2.0) / (n + mu_eff + 5.0)
        ds = 1.0 + 2.0 * max(0.0, np.sqrt((mu_eff - 1.0) / (n + 1.0)) - 1.0) + cs
        cc = (4.0 + mu_eff / n) / (n + 4.0 + 2.0 * mu_eff / n)
        c1 = 2.0 / ((n + 1.3) ** 2 + mu_eff)
        cmu = min(1.0 - c1, 2.0 * (mu_eff - 2.0 + 1.0 / mu_eff) / ((n + 2.0) ** 2 + mu_eff))
        chi_n = np.sqrt(n) * (1.0 - 1.0 / (4.0 * n) + 1.0 / (21.0 * n * n))
        return {
            "mean": mean.tolist(),
            "sigma": float(sigma),
            "pc": np.zeros(self.dim, dtype=np.float64).tolist(),
            "ps": np.zeros(self.dim, dtype=np.float64).tolist(),
            "C": np.eye(self.dim, dtype=np.float64).tolist(),
            "mu": mu,
            "weights": w.tolist(),
            "mu_eff": mu_eff,
            "cs": cs,
            "ds": ds,
            "cc": cc,
            "c1": c1,
            "cmu": cmu,
            "chi_n": float(chi_n),
            "gen": 0,
            "restart_id": int(restart_id),
            "stagnant_gens": 0,
            "best_restart_score": -1e12,
        }

    def run(
        self,
        evaluator: BatchEvaluatorProtocol,
        *,
        max_generations: int | None = None,
    ) -> SearcherResult:
        rng = np.random.default_rng(self.seed)
        records: list[EvalPointResult] = []
        state: dict[str, Any]

        ckpt = load_checkpoint(self.checkpoint_path) if self.checkpoint_path is not None else None
        if ckpt is not None:
            records = [EvalPointResult.from_dict(r) for r in ckpt["records"]]
            state = dict(ckpt["cma_state"])
            rng.bit_generator.state = ckpt["rng_state"]
        else:
            init_mean = rng.uniform(0.2, 0.8, size=self.dim)
            state = self._init_cma_state(init_mean, self.sigma0, restart_id=0)

        lo, hi = self.seed_range
        span = max(1, hi - lo + 1)
        gens_done = 0

        while len(records) < self.budget:
            if max_generations is not None and gens_done >= max_generations:
                break

            rem = self.budget - len(records)
            batch_lam = min(self.pop_size, rem)

            c_mat = np.asarray(state["C"], dtype=np.float64)
            c_mat = 0.5 * (c_mat + c_mat.T)
            eigvals, eigvecs = np.linalg.eigh(c_mat)
            eigvals = np.maximum(eigvals, 1e-12)
            b_d_mat = eigvecs @ np.diag(np.sqrt(eigvals))
            invsqrt_c = eigvecs @ np.diag(1.0 / np.sqrt(eigvals)) @ eigvecs.T

            mean = np.asarray(state["mean"], dtype=np.float64)
            sigma = float(state["sigma"])
            z_pop = rng.normal(size=(batch_lam, self.dim))
            y_pop = z_pop @ b_d_mat.T
            raw_x = mean[None, :] + sigma * y_pop
            u_pop = reflect_unit_cube(raw_x)

            restart_id = int(state["restart_id"])
            eval_seed = lo + ((self.seed - lo + restart_id) % span)
            seed_batch = np.full(batch_lam, eval_seed, dtype=np.int64)

            batch_res = evaluator.evaluate_batch(
                u_pop, seed_batch, simulate_non_controllable=self.simulate_non_controllable
            )
            records.extend(batch_res)
            scores = np.array([r.search_score for r in batch_res], dtype=np.float64)

            if batch_lam >= int(state["mu"]):
                order = np.argsort(-scores)
                mu = int(state["mu"])
                weights = np.asarray(state["weights"], dtype=np.float64)
                sel_u = u_pop[order[:mu]]
                step_mat = (sel_u - mean[None, :]) / max(sigma, 1e-12)
                y_w = np.sum(weights[:, None] * step_mat, axis=0)
                new_mean = reflect_unit_cube(mean + sigma * y_w)

                cs = float(state["cs"])
                ds = float(state["ds"])
                cc = float(state["cc"])
                c1 = float(state["c1"])
                cmu = float(state["cmu"])
                mu_eff = float(state["mu_eff"])
                chi_n = float(state["chi_n"])

                ps = np.asarray(state["ps"], dtype=np.float64)
                pc = np.asarray(state["pc"], dtype=np.float64)
                ps = (1.0 - cs) * ps + np.sqrt(cs * (2.0 - cs) * mu_eff) * (invsqrt_c @ y_w)
                gen = int(state["gen"]) + 1
                hsig = float(
                    np.linalg.norm(ps) / np.sqrt(max(1e-12, 1.0 - (1.0 - cs) ** (2 * gen)))
                    < (1.4 + 2.0 / (self.dim + 1.0)) * chi_n
                )
                pc = (1.0 - cc) * pc + hsig * np.sqrt(cc * (2.0 - cc) * mu_eff) * y_w

                sel_y = (sel_u - mean[None, :]) / max(sigma, 1e-12)
                rank_mu = (sel_y.T * weights[None, :]) @ sel_y
                c_next = (
                    (1.0 - c1 - cmu) * c_mat
                    + c1 * (np.outer(pc, pc) + (1.0 - hsig) * cc * (2.0 - cc) * c_mat)
                    + cmu * rank_mu
                )
                sigma_next = float(
                    np.clip(
                        sigma * np.exp((cs / ds) * (np.linalg.norm(ps) / chi_n - 1.0)),
                        1e-5,
                        0.6,
                    )
                )

                gen_best = float(np.max(scores))
                if gen_best > float(state["best_restart_score"]) + 1e-6:
                    state["best_restart_score"] = gen_best
                    state["stagnant_gens"] = 0
                else:
                    state["stagnant_gens"] = int(state["stagnant_gens"]) + 1

                if sigma_next < 1e-4 or int(state["stagnant_gens"]) >= 12:
                    new_restart_mean = rng.uniform(0.15, 0.85, size=self.dim)
                    state = self._init_cma_state(
                        new_restart_mean, self.sigma0, restart_id=restart_id + 1
                    )
                else:
                    state["mean"] = new_mean.tolist()
                    state["sigma"] = sigma_next
                    state["pc"] = pc.tolist()
                    state["ps"] = ps.tolist()
                    state["C"] = (0.5 * (c_next + c_next.T)).tolist()
                    state["gen"] = gen

            gens_done += 1
            if self.checkpoint_path is not None:
                save_checkpoint_atomic(
                    self.checkpoint_path,
                    {
                        "searcher": self.searcher_name,
                        "cma_state": state,
                        "rng_state": rng.bit_generator.state,
                        "records": [r.to_dict() for r in records],
                    },
                )

        return _summarize_records(
            searcher_name=self.searcher_name,
            records=records,
            extra={
                "completed": len(records) >= self.budget,
                "restarts": int(state["restart_id"]),
            },
        )


def _compute_gamma_m(indicator_chains: np.ndarray, p_m: float) -> float:
    """Au & Beck (2001) lag-correlation factor gamma_m across Markov chains."""
    n_chains, chain_len = indicator_chains.shape
    if chain_len <= 1 or p_m <= 0.0 or p_m >= 1.0:
        return 0.0
    r0 = p_m * (1.0 - p_m)
    if r0 <= 1e-12:
        return 0.0
    ind_f = indicator_chains.astype(np.float64)
    gamma = 0.0
    for k in range(1, chain_len):
        rk = float(np.mean(ind_f[:, : chain_len - k] * ind_f[:, k:])) - p_m * p_m
        rho_k = rk / r0
        gamma += 2.0 * (1.0 - k / float(chain_len)) * rho_k
    return float(max(0.0, gamma))


class SubsetSimulationSearcher:
    """Au & Beck (2001) Subset Simulation for rare-event failure probability on [0, 1]^dim."""

    def __init__(
        self,
        *,
        dim: int,
        n_per_level: int = 100,
        p0: float = 0.2,
        max_levels: int = 4,
        failure_threshold: float = 1.0,
        proposal_halfwidth: float = 0.25,
        seed_jump_prob: float = 0.25,
        seed: int = 5000,
        seed_range: tuple[int, int] = (5000, 9999),
        simulate_non_controllable: bool = False,
        checkpoint_path: str | Path | None = None,
        searcher_name: str = "subset_sim",
    ) -> None:
        self.dim = int(dim)
        self.p0 = float(p0)
        if not (0.0 < self.p0 < 1.0):
            raise ValueError(f"p0 must be in (0, 1), got {p0}")
        self.n_per_level = int(n_per_level)
        self.n_seeds = max(1, int(round(self.p0 * self.n_per_level)))
        self.chain_len = max(2, int(self.n_per_level // self.n_seeds))
        self.n_level = self.n_seeds * self.chain_len
        self.max_levels = max(1, int(max_levels))
        self.failure_threshold = float(failure_threshold)
        self.proposal_halfwidth = float(proposal_halfwidth)
        self.seed_jump_prob = float(seed_jump_prob)
        self.seed = int(seed)
        self.seed_range = (int(seed_range[0]), int(seed_range[1]))
        self.simulate_non_controllable = bool(simulate_non_controllable)
        self.checkpoint_path = None if checkpoint_path is None else Path(checkpoint_path)
        self.searcher_name = searcher_name

    def _finalize_estimate(
        self,
        *,
        level_thresholds: list[float],
        level_probs: list[float],
        level_gammas: list[float],
        level_cov_sqs: list[float],
        p_ctrl_0: float,
        n_ctrl_0: int,
        reached_threshold: bool,
        levels_run: int,
        p_fail_final: float | None = None,
    ) -> RareEventEstimate:
        p_safe_ctrl = max(float(p_ctrl_0), 1e-6)
        cov_ctrl_sq = (
            (1.0 - p_ctrl_0) / max(1, n_ctrl_0) if (0.0 < p_ctrl_0 < 1.0 and n_ctrl_0 > 0) else 0.0
        )
        cov_total = float(np.sqrt(sum(level_cov_sqs) + cov_ctrl_sq))

        if reached_threshold and p_fail_final is not None and p_fail_final > 0.0:
            p_uncond = float(p_fail_final)
            p_cond = float(min(1.0, p_uncond / p_safe_ctrl))
            if levels_run == 1:
                k_approx = int(round(p_cond * max(1, n_ctrl_0)))
                ci_low, ci_high = clopper_pearson_ci(k_approx, max(1, n_ctrl_0))
                ub95 = clopper_pearson_upper(k_approx, max(1, n_ctrl_0))
            else:
                sigma_ln = float(np.sqrt(np.log1p(cov_total**2)))
                ci_low = float(np.clip(p_cond * np.exp(-1.96 * sigma_ln), 0.0, 1.0))
                ci_high = float(np.clip(p_cond * np.exp(1.96 * sigma_ln), 0.0, 1.0))
                ub95 = float(np.clip(p_cond * np.exp(1.6448536 * sigma_ln), 0.0, 1.0))
        else:
            p_uncond = 0.0
            p_cond = 0.0
            ci_low = 0.0
            prod_prev = float(np.prod(level_probs)) if level_probs else 1.0
            last_gamma = level_gammas[-1] if level_gammas else 0.0
            n_eff_last = max(1.0, float(self.n_level) / (1.0 + last_gamma))
            ub95 = float(min(1.0, (prod_prev / p_safe_ctrl) * (1.0 - (0.05 ** (1.0 / n_eff_last)))))
            ci_high = ub95

        return RareEventEstimate(
            p_fail_uncond=p_uncond,
            p_fail_cond_ctrl=p_cond,
            ci_low_cond=ci_low,
            ci_high_cond=ci_high,
            ub95_cond=ub95,
            cov_total=cov_total,
            p_ctrl_level0=float(p_ctrl_0),
            levels_run=levels_run,
            level_thresholds=tuple(float(v) for v in level_thresholds),
            level_probs=tuple(float(v) for v in level_probs),
            level_gamma_corr=tuple(float(v) for v in level_gammas),
            reached_failure_threshold=reached_threshold,
        )

    def run(
        self,
        evaluator: BatchEvaluatorProtocol,
        *,
        max_levels_to_run: int | None = None,
    ) -> SearcherResult:
        rng = np.random.default_rng(self.seed)
        lo, hi = self.seed_range
        records: list[EvalPointResult] = []
        state: dict[str, Any] = {
            "level": 0,
            "halfwidth": self.proposal_halfwidth,
            "level_thresholds": [],
            "level_probs": [],
            "level_gammas": [],
            "level_cov_sqs": [],
            "p_ctrl_0": 0.0,
            "n_ctrl_0": 0,
            "seed_u": [],
            "seed_s": [],
            "seed_scores": [],
            "prod_p": 1.0,
            "done": False,
            "reached_threshold": False,
            "p_fail_final": 0.0,
        }

        if self.checkpoint_path is not None:
            ckpt = load_checkpoint(self.checkpoint_path)
            if ckpt is not None:
                records = [EvalPointResult.from_dict(r) for r in ckpt["records"]]
                state = dict(ckpt["subsim_state"])
                rng.bit_generator.state = ckpt["rng_state"]

        levels_executed = 0
        while (not bool(state["done"])) and int(state["level"]) < self.max_levels:
            if max_levels_to_run is not None and levels_executed >= max_levels_to_run:
                break

            m = int(state["level"])
            if m == 0:
                u0 = rng.random((self.n_level, self.dim), dtype=np.float64)
                s0 = rng.integers(lo, hi + 1, size=self.n_level, dtype=np.int64)
                res0 = evaluator.evaluate_batch(
                    u0, s0, simulate_non_controllable=self.simulate_non_controllable
                )
                records.extend(res0)
                scores_flat = np.array([r.search_score for r in res0], dtype=np.float64)
                ctrl0 = np.array([r.is_controllable for r in res0], dtype=bool)
                state["n_ctrl_0"] = int(np.sum(ctrl0))
                state["p_ctrl_0"] = float(np.mean(ctrl0))
                chain_u = u0
                chain_s = s0
                chain_scores_2d = scores_flat.reshape(1, self.n_level)
            else:
                curr_u = np.asarray(state["seed_u"], dtype=np.float64)
                curr_s = np.asarray(state["seed_s"], dtype=np.int64)
                curr_scores = np.asarray(state["seed_scores"], dtype=np.float64)
                b_prev = float(state["level_thresholds"][-1])
                delta_m = float(state["halfwidth"])

                all_u = np.zeros((self.n_seeds, self.chain_len, self.dim), dtype=np.float64)
                all_s = np.zeros((self.n_seeds, self.chain_len), dtype=np.int64)
                all_scores = np.zeros((self.n_seeds, self.chain_len), dtype=np.float64)
                all_u[:, 0, :] = curr_u
                all_s[:, 0] = curr_s
                all_scores[:, 0] = curr_scores

                n_accept = 0
                n_prop = 0
                for step_t in range(1, self.chain_len):
                    # Symmetric reflected uniform step on [0, 1]^dim + symmetric uniform seed jump
                    step_eta = rng.uniform(-delta_m, delta_m, size=(self.n_seeds, self.dim))
                    cand_u = reflect_unit_cube(curr_u + step_eta)
                    jump_mask = rng.random(self.n_seeds) < self.seed_jump_prob
                    cand_s = np.where(
                        jump_mask,
                        rng.integers(lo, hi + 1, size=self.n_seeds, dtype=np.int64),
                        curr_s,
                    )
                    step_res = evaluator.evaluate_batch(
                        cand_u, cand_s, simulate_non_controllable=self.simulate_non_controllable
                    )
                    records.extend(step_res)
                    cand_scores = np.array([r.search_score for r in step_res], dtype=np.float64)

                    acc = cand_scores >= b_prev
                    n_accept += int(np.sum(acc))
                    n_prop += self.n_seeds
                    curr_u = np.where(acc[:, None], cand_u, curr_u)
                    curr_s = np.where(acc, cand_s, curr_s)
                    curr_scores = np.where(acc, cand_scores, curr_scores)

                    all_u[:, step_t, :] = curr_u
                    all_s[:, step_t] = curr_s
                    all_scores[:, step_t] = curr_scores

                acc_rate = float(n_accept / max(1, n_prop))
                if acc_rate < 0.25:
                    state["halfwidth"] = max(0.03, 0.70 * delta_m)
                elif acc_rate > 0.55:
                    state["halfwidth"] = min(0.45, 1.30 * delta_m)

                chain_u = all_u.reshape(self.n_level, self.dim)
                chain_s = all_s.reshape(self.n_level)
                scores_flat = all_scores.reshape(self.n_level)
                chain_scores_2d = all_scores

            k_fail = int(np.sum(scores_flat >= self.failure_threshold))
            is_last_level = m == (self.max_levels - 1)
            if k_fail >= self.n_seeds or (is_last_level and k_fail > 0):
                p_last = float(k_fail / self.n_level)
                ind_fail = chain_scores_2d >= self.failure_threshold
                gamma_m = 0.0 if m == 0 else _compute_gamma_m(ind_fail, p_last)
                cov_sq_m = ((1.0 - p_last) / max(p_last * self.n_level, 1e-12)) * (1.0 + gamma_m)
                state["level_thresholds"].append(self.failure_threshold)
                state["level_probs"].append(p_last)
                state["level_gammas"].append(gamma_m)
                state["level_cov_sqs"].append(cov_sq_m)
                state["p_fail_final"] = float(state["prod_p"]) * p_last
                state["reached_threshold"] = True
                state["done"] = True
                state["level"] = m + 1
            else:
                order = np.argsort(-scores_flat, kind="mergesort")
                top_idx = order[: self.n_seeds]
                s_sorted = scores_flat[order]
                if self.n_seeds < self.n_level:
                    b_m = float(0.5 * (s_sorted[self.n_seeds - 1] + s_sorted[self.n_seeds]))
                else:
                    b_m = float(s_sorted[-1])
                b_m = min(b_m, self.failure_threshold - 1e-12)
                n_exceed = int(np.sum(scores_flat >= b_m))
                p_m = float(max(1, n_exceed) / self.n_level)
                ind_m = chain_scores_2d >= b_m
                gamma_m = 0.0 if m == 0 else _compute_gamma_m(ind_m, p_m)
                cov_sq_m = ((1.0 - p_m) / max(p_m * self.n_level, 1e-12)) * (1.0 + gamma_m)

                state["level_thresholds"].append(b_m)
                state["level_probs"].append(p_m)
                state["level_gammas"].append(gamma_m)
                state["level_cov_sqs"].append(cov_sq_m)
                state["prod_p"] = float(state["prod_p"]) * p_m
                state["seed_u"] = chain_u[top_idx].tolist()
                state["seed_s"] = chain_s[top_idx].tolist()
                state["seed_scores"] = scores_flat[top_idx].tolist()
                state["level"] = m + 1
                if is_last_level:
                    state["done"] = True

            levels_executed += 1
            if self.checkpoint_path is not None:
                save_checkpoint_atomic(
                    self.checkpoint_path,
                    {
                        "searcher": self.searcher_name,
                        "subsim_state": state,
                        "rng_state": rng.bit_generator.state,
                        "records": [r.to_dict() for r in records],
                    },
                )

        rare = self._finalize_estimate(
            level_thresholds=list(state["level_thresholds"]),
            level_probs=list(state["level_probs"]),
            level_gammas=list(state["level_gammas"]),
            level_cov_sqs=list(state["level_cov_sqs"]),
            p_ctrl_0=float(state["p_ctrl_0"]),
            n_ctrl_0=int(state["n_ctrl_0"]),
            reached_threshold=bool(state["reached_threshold"]),
            levels_run=int(state["level"]),
            p_fail_final=float(state["p_fail_final"]),
        )
        return _summarize_records(
            searcher_name=self.searcher_name,
            records=records,
            rare_event_estimate=rare,
            extra={
                "completed": bool(state["done"]),
                "final_halfwidth": float(state["halfwidth"]),
            },
        )
