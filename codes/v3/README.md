# adcs-rl (v0.2.0) — Fault-Tolerant Spacecraft ADCS & CCR v3 Research Platform

A standalone, modular, reproducible spacecraft attitude determination and control system (ADCS) research platform (`codes/v3/`) extending CCR v2 (`codes/v2/`, frozen at tag `v2-final`) to evaluate **Assured Capability-Gated Residual Reinforcement Learning** against classical, published adaptive FTC, and RTA-filtered RL baselines.

## Reference Spacecraft Plant (`spacecraft_config.yaml`)

- `spacecraft_reference_001`: 100 kg rigid spacecraft, **3 orthogonal reaction wheels** (`±0.15 N·m`, `±6.0 N·m·s`, `tau_c = 0.1 s`), **3 orthogonal magnetorquers** (`±2.0 A·m²`), `5 Hz` control cycle, `100 Hz` RK4 plant (`fast_rk4`), official degree-13 IAGA IGRF-14 geomagnetic field, gravity gradient + residual magnetic dipole disturbances.

## Repository Layout

- `AGENT_MISSION.md` — v3 master execution contract, phase gates (V3-P0–V3-P12), and HITL rules.
- `CONTROL_ARCHITECTURE.md` — CCR control and fault-tolerance architecture specification.
- `RESEARCH_PROTOCOL.md` — v2 protocol preserved for provenance (v3 protocol drafted in `RESEARCH_PROTOCOL_V3.md` at P2).
- `spacecraft_config.yaml` — Reference 100 kg spacecraft plant configuration (`spacecraft_reference_001`).
- `src/adcs/` — Standalone Python package (`pythonpath = ["src"]`).
- `tests/` — Unit, physics, controller, fault-injection, integration, and regression tests.
- `configs/` — YAML configuration files.
- `docs/V3_AUDIT.md` — V3-P0 codebase audit, verified architecture, discrepancy resolution, and `D-20` proposal.
- `docs/agent_reports/` — V3 phase-by-phase verification reports.

## Standalone Installation & Verification

Run from `codes/v3/` using system Python 3.14 (without overwriting global `v2` packages) and the read-only Basilisk 2.12.2 environment (`..\v2\.venv_bsk`):

```powershell
# 1. Lint & core unit/physics/regression suite (Python 3.14)
$env:PYTHONPATH = "src"
python -m ruff check --no-cache src tests scripts
python -m pytest -v -p no:cacheprovider

# 2. Basilisk 2.12.2 cross-validation using codes/v3/src (read-only .venv_bsk)
..\v2\.venv_bsk\Scripts\python.exe -m pytest -v -p no:cacheprovider tests/integration/test_phase3_basilisk.py
```
