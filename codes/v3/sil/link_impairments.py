"""Configurable transport delay, jitter, packet corruption/loss, hold-last & watchdog model."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class LinkImpairmentConfig:
    """Parameters governing the simulated SIL/PIL UDP transport channel."""

    mean_delay_ms: float = 0.0
    jitter_std_ms: float = 0.0
    packet_loss_prob: float = 0.0
    corrupt_crc_prob: float = 0.0
    watchdog_limit_misses: int = 2
    substep_s: float = 0.01  # 10 ms plant actuation resolution inside 200 ms cycle


class LinkWatchdogTracker:
    """Maintains deterministic/stochastic packet-loss and delay schedule + hold-last fallback."""

    def __init__(self, cfg: LinkImpairmentConfig, *, seed: int = 8810) -> None:
        self.cfg = cfg
        self._rng = np.random.default_rng(seed)
        self._last_rw_cmd = np.zeros(3, dtype=np.float64)
        self._last_mtq_cmd = np.zeros(3, dtype=np.float64)
        self._consecutive_misses = 0
        self._total_dropped = 0
        self._total_corrupted = 0
        self._watchdog_trips = 0

    @property
    def stats(self) -> dict[str, int]:
        return {
            "total_dropped": self._total_dropped,
            "total_corrupted": self._total_corrupted,
            "watchdog_trips": self._watchdog_trips,
        }

    def reset(self) -> None:
        self._last_rw_cmd = np.zeros(3, dtype=np.float64)
        self._last_mtq_cmd = np.zeros(3, dtype=np.float64)
        self._consecutive_misses = 0
        self._total_dropped = 0
        self._total_corrupted = 0
        self._watchdog_trips = 0

    def sample_delay_s(self) -> float:
        d_ms = self.cfg.mean_delay_ms
        if self.cfg.jitter_std_ms > 0.0:
            d_ms += float(self._rng.normal(0.0, self.cfg.jitter_std_ms))
        return max(0.0, d_ms) / 1000.0

    def should_drop(self) -> bool:
        return bool(
            self.cfg.packet_loss_prob > 0.0 and self._rng.random() < self.cfg.packet_loss_prob
        )

    def should_corrupt(self) -> bool:
        return bool(
            self.cfg.corrupt_crc_prob > 0.0 and self._rng.random() < self.cfg.corrupt_crc_prob
        )

    def on_valid_response(
        self, rw_cmd: np.ndarray, mtq_cmd: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        self._last_rw_cmd = np.asarray(rw_cmd, dtype=np.float64).copy()
        self._last_mtq_cmd = np.asarray(mtq_cmd, dtype=np.float64).copy()
        self._consecutive_misses = 0
        return self._last_rw_cmd, self._last_mtq_cmd

    def on_missed_or_corrupt(self, *, corrupted: bool = False) -> tuple[np.ndarray, np.ndarray]:
        self._consecutive_misses += 1
        if corrupted:
            self._total_corrupted += 1
        else:
            self._total_dropped += 1
        if self._consecutive_misses > self.cfg.watchdog_limit_misses:
            # Watchdog fallback: zero unsafe residual hold / safe zero torque if link sustained dead
            self._watchdog_trips += 1
            return np.zeros(3, dtype=np.float64), np.zeros(3, dtype=np.float64)
        return self._last_rw_cmd.copy(), self._last_mtq_cmd.copy()
