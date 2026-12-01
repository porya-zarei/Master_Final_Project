"""Unified v3 controller arm specifications and factory (`AGENT_MISSION.md` §8)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from adcs.control.allocation import AllocationConfig
from adcs.control.classical import (
    AdaptiveSlidingModeFTC,
    AFTCConfig,
    StrongClassicalController,
)
from adcs.control.residual_rl import (
    CCRController,
    CCRControllerConfig,
    ResidualPolicyProtocol,
)
from adcs.control.safety import GateConfig, RTAConfig, RTAController
from adcs.control.supervisor import SupervisorConfig
from adcs.estimation.capability import CapabilityEstimatorConfig
from adcs.utils.config import SpacecraftConfig


@dataclass(frozen=True)
class ArmSpec:
    """Metadata specifying one v3 protocol arm or ablation (`RESEARCH_PROTOCOL_V3.md` §5)."""

    arm_id: str
    role: str  # "main", "appendix", "ablation", "screening"
    deployable: bool
    requires_policy: bool
    use_oracle_capability: bool
    description: str


V3_ARM_SPECS: dict[str, ArmSpec] = {
    "A3_strong_classical": ArmSpec(
        arm_id="A3_strong_classical",
        role="main",
        deployable=True,
        requires_policy=False,
        use_oracle_capability=False,
        description="Strong in-house classical baseline (LQR + ESO + cap_alloc + schedule)",
    ),
    "A3_v2_estimator": ArmSpec(
        arm_id="A3_v2_estimator",
        role="appendix",
        deployable=True,
        requires_policy=False,
        use_oracle_capability=False,
        description=(
            "Appendix falsification arm: A3_strong_classical with legacy v2 isotropic RLS "
            "(use_kulhavy_directional_forgetting=False)"
        ),
    ),
    "A8_aftc": ArmSpec(
        arm_id="A8_aftc",
        role="main",
        deployable=True,
        requires_policy=False,
        use_oracle_capability=False,
        description=(
            "Published adaptive sliding-mode FTC with cap_alloc "
            "(Xiao et al. 2012 / Cai et al. 2008)"
        ),
    ),
    "A7Z_zero_residual": ArmSpec(
        arm_id="A7Z_zero_residual",
        role="main",
        deployable=True,
        requires_policy=False,
        use_oracle_capability=False,
        description="CCR v3 backbone + gate + v3 supervisor with tau_rl == 0",
    ),
    "A4_unstructured_rl": ArmSpec(
        arm_id="A4_unstructured_rl",
        role="main",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description="ESO backbone + cap_alloc + ungated SAC residual",
    ),
    "A9_rl_rta": ArmSpec(
        arm_id="A9_rl_rta",
        role="main",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description=(
            "Same SAC policy class + ESO backbone filtered by CBF-QP / Simplex RTA"
        ),
    ),
    "A10_ccr_v3": ArmSpec(
        arm_id="A10_ccr_v3",
        role="main",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description=(
            "Proposed CCR v3: ESO backbone + rho*alpha*G gate + v3 supervisor + SAC"
        ),
    ),
    "A6_rl_oracle_gate": ArmSpec(
        arm_id="A6_rl_oracle_gate",
        role="main",
        deployable=False,
        requires_policy=True,
        use_oracle_capability=True,
        description="Privileged oracle-capability-gated RL reference (NON-DEPLOYABLE)",
    ),
    "A7R_random_residual": ArmSpec(
        arm_id="A7R_random_residual",
        role="appendix",
        deployable=True,
        requires_policy=False,
        use_oracle_capability=False,
        description="Same as A7Z with seeded uniform bounded random residual through full v3 gate",
    ),
    "A10-no_rho": ArmSpec(
        arm_id="A10-no_rho",
        role="ablation",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description="Single-factor ablation: A10 without need scalar rho",
    ),
    "A10-no_alpha": ArmSpec(
        arm_id="A10-no_alpha",
        role="ablation",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description="Single-factor ablation: A10 without trust scalar alpha",
    ),
    "A10-no_G": ArmSpec(
        arm_id="A10-no_G",
        role="ablation",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description="Single-factor ablation: A10 without directional gate G",
    ),
    "A10-no_supervisor": ArmSpec(
        arm_id="A10-no_supervisor",
        role="ablation",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description="Single-factor ablation: A10 without M0-M4 supervisor",
    ),
    "A10-geom_G": ArmSpec(
        arm_id="A10-geom_G",
        role="ablation",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description="Single-factor ablation: geometry-aware support projection G",
    ),
    "A10-lqr_backbone": ArmSpec(
        arm_id="A10-lqr_backbone",
        role="ablation",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description="Separately trained ablation: A10 with CARE-LQR backbone only (no ESO)",
    ),
    "A10-noise_trained": ArmSpec(
        arm_id="A10-noise_trained",
        role="ablation",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description="Separately trained ablation: symmetric noisy actor & critic inside gate",
    ),
    "A10a_clean_obs": ArmSpec(
        arm_id="A10a_clean_obs",
        role="screening",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description="Screening candidate A10a: clean-trained inside gate, noisy-deployed",
    ),
    "A10b_asym_critic": ArmSpec(
        arm_id="A10b_asym_critic",
        role="screening",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description=(
            "Screening candidate A10b: asymmetric critic (noisy onboard actor, clean critic)"
        ),
    ),
    "A10-eps0.025": ArmSpec(
        arm_id="A10-eps0.025",
        role="appendix",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description=(
            "Non-selectable appendix arm: A10_ccr_v3 trained & evaluated at eps_g = 0.025 N*m "
            "(H3 clamp sensitivity)"
        ),
    ),
    "A4_unstructured_rl_eps0.06": ArmSpec(
        arm_id="A4_unstructured_rl_eps0.06",
        role="appendix",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description=(
            "Labelled secondary arm: ungated SAC residual at legacy v2 ceiling eps_g = 0.06 N*m"
        ),
    ),
    "A10-aftc_backbone": ArmSpec(
        arm_id="A10-aftc_backbone",
        role="exploratory",
        deployable=True,
        requires_policy=True,
        use_oracle_capability=False,
        description=(
            "Exploratory (outside F1-F3, not covered by P6 theory): "
            "A8_aftc backbone + full CCR v3 gate/supervisor + SAC"
        ),
    ),
}

# Pre-registered HITL Gate #2 (AMEND-05) uniform residual authority clamp for primary RL arms
V3_DEFAULT_EPS_G_NM: float = 0.015

# Locked val-tuned configuration selected in E-33 (`c10_lam22_fast`, zero test access)
DEFAULT_TUNED_AFTC_CONFIG = AFTCConfig(
    lambda_smc=0.22,
    k_s_scale=0.18,
    max_slew_rate_rad_s=0.08,
    gamma_d=2.5,
    sigma_d=0.015,
    d_hat_limit_frac=0.85,
    gamma_kappa=0.30,
    sigma_kappa=0.08,
    kappa_init_nm=0.004,
    kappa_max_nm=0.045,
    boundary_layer_rad_s=0.005,
    min_gamma_obs_for_adapt=0.35,
)


def default_cap_alloc() -> AllocationConfig:
    """Shared capability-aware allocator configuration across all fair v3 arms."""
    return AllocationConfig(
        capability_aware=True,
        use_conservative_effectiveness=False,
        compensate_bias=True,
        mtq_assist_enabled=True,
        mtq_unload_gain=0.004,
    )


def default_v3_supervisor_config() -> SupervisorConfig:
    """Default v3 supervisor config with physics-grounded infeasibility detection."""
    return SupervisorConfig(use_v3_physics_infeasibility=True)


def default_v3_gate_config(
    *,
    eps_g_nm: float = V3_DEFAULT_EPS_G_NM,
    enable_rho: bool = True,
    enable_alpha: bool = True,
    enable_directional_g: bool = True,
    use_supervisor: bool = True,
    use_geometry_projection: bool = False,
) -> GateConfig:
    """Construct a v3 `GateConfig` with shared residual torque ceiling `eps_g_nm`."""
    return GateConfig(
        enable_rho=enable_rho,
        enable_alpha=enable_alpha,
        enable_directional_g=enable_directional_g,
        use_supervisor=use_supervisor,
        use_geometry_projection=use_geometry_projection,
        max_residual_torque_nm=eps_g_nm,
    )


def build_v3_arm(
    arm_id: str,
    sc_config: SpacecraftConfig,
    policy: ResidualPolicyProtocol | None = None,
    *,
    eps_g_nm: float = V3_DEFAULT_EPS_G_NM,
    aftc_config: AFTCConfig | None = None,
    rta_config: RTAConfig | None = None,
    supervisor_config: SupervisorConfig | None = None,
    random_seed: int = 0,
) -> tuple[Any, bool]:
    """Instantiate any pre-registered v3 arm and return `(controller, use_oracle_capability)`."""
    if arm_id not in V3_ARM_SPECS:
        raise ValueError(f"Unknown v3 arm_id: {arm_id!r}")
    spec = V3_ARM_SPECS[arm_id]
    alloc = default_cap_alloc()
    sup = default_v3_supervisor_config() if supervisor_config is None else supervisor_config

    if arm_id == "A3_strong_classical":
        return StrongClassicalController(sc_config), False

    if arm_id == "A3_v2_estimator":
        ctrl_v2 = StrongClassicalController(sc_config, name="A3_v2_estimator")
        ctrl_v2.preferred_capability_config = CapabilityEstimatorConfig.from_spacecraft(
            sc_config,
            use_kulhavy_directional_forgetting=False,
        )
        return ctrl_v2, False

    if arm_id == "A8_aftc":
        cfg_aftc = DEFAULT_TUNED_AFTC_CONFIG if aftc_config is None else aftc_config
        return AdaptiveSlidingModeFTC(sc_config, cfg_aftc, alloc, name="A8_aftc"), False

    if arm_id == "A9_rl_rta":
        if rta_config is None:
            cfg_rta = RTAConfig(
                name="A9_rl_rta",
                action_scale_nm=eps_g_nm,
                use_eso_backbone=True,
                allocation=alloc,
            )
        else:
            cfg_rta = rta_config
        return RTAController(sc_config, policy, cfg_rta), False

    if arm_id == "A7Z_zero_residual":
        cfg = CCRControllerConfig(
            name="A7Z_zero_residual",
            action_scale_nm=eps_g_nm,
            use_eso_backbone=True,
            allocation=alloc,
            gate=default_v3_gate_config(eps_g_nm=eps_g_nm),
            supervisor=sup,
            residual_mode="zero",
        )
        return CCRController(sc_config, None, cfg), False

    if arm_id == "A7R_random_residual":
        cfg = CCRControllerConfig(
            name="A7R_random_residual",
            action_scale_nm=eps_g_nm,
            use_eso_backbone=True,
            allocation=alloc,
            gate=default_v3_gate_config(eps_g_nm=eps_g_nm),
            supervisor=sup,
            residual_mode="random",
            random_residual_seed=random_seed,
            random_residual_scale=1.0,
        )
        return CCRController(sc_config, None, cfg), False

    if arm_id in ("A4_unstructured_rl", "A4_unstructured_rl_eps0.06"):
        eps_a4 = 0.06 if arm_id == "A4_unstructured_rl_eps0.06" else eps_g_nm
        cfg = CCRControllerConfig(
            name=arm_id,
            action_scale_nm=eps_a4,
            use_eso_backbone=True,
            allocation=alloc,
            gate=default_v3_gate_config(
                eps_g_nm=eps_a4,
                enable_rho=False,
                enable_alpha=False,
                enable_directional_g=False,
                use_supervisor=False,
            ),
            supervisor=sup,
            residual_mode="policy",
        )
        return CCRController(sc_config, policy, cfg), False

    if arm_id in (
        "A10_ccr_v3",
        "A10a_clean_obs",
        "A10b_asym_critic",
        "A10-noise_trained",
        "A10-eps0.025",
    ):
        eps_a10 = 0.025 if arm_id == "A10-eps0.025" else eps_g_nm
        cfg = CCRControllerConfig(
            name=arm_id,
            action_scale_nm=eps_a10,
            use_eso_backbone=True,
            allocation=alloc,
            gate=default_v3_gate_config(eps_g_nm=eps_a10),
            supervisor=sup,
            residual_mode="policy",
        )
        return CCRController(sc_config, policy, cfg), False

    if arm_id == "A6_rl_oracle_gate":
        cfg = CCRControllerConfig(
            name="A6_rl_oracle_gate",
            action_scale_nm=eps_g_nm,
            use_eso_backbone=True,
            allocation=alloc,
            gate=default_v3_gate_config(eps_g_nm=eps_g_nm),
            supervisor=sup,
            residual_mode="policy",
        )
        return CCRController(sc_config, policy, cfg), spec.use_oracle_capability

    # Single-factor ablations
    gate_ablation_map = {
        "A10-no_rho": default_v3_gate_config(eps_g_nm=eps_g_nm, enable_rho=False),
        "A10-no_alpha": default_v3_gate_config(eps_g_nm=eps_g_nm, enable_alpha=False),
        "A10-no_G": default_v3_gate_config(eps_g_nm=eps_g_nm, enable_directional_g=False),
        "A10-no_supervisor": default_v3_gate_config(eps_g_nm=eps_g_nm, use_supervisor=False),
        "A10-geom_G": default_v3_gate_config(eps_g_nm=eps_g_nm, use_geometry_projection=True),
    }
    if arm_id in gate_ablation_map:
        cfg = CCRControllerConfig(
            name=arm_id,
            action_scale_nm=eps_g_nm,
            use_eso_backbone=True,
            allocation=alloc,
            gate=gate_ablation_map[arm_id],
            supervisor=sup,
            residual_mode="policy",
        )
        return CCRController(sc_config, policy, cfg), False

    if arm_id == "A10-lqr_backbone":
        cfg = CCRControllerConfig(
            name=arm_id,
            action_scale_nm=eps_g_nm,
            use_eso_backbone=False,
            allocation=alloc,
            gate=default_v3_gate_config(eps_g_nm=eps_g_nm),
            supervisor=sup,
            residual_mode="policy",
        )
        return CCRController(sc_config, policy, cfg), False

    if arm_id == "A10-aftc_backbone":
        cfg_aftc = DEFAULT_TUNED_AFTC_CONFIG if aftc_config is None else aftc_config
        cfg = CCRControllerConfig(
            name=arm_id,
            action_scale_nm=eps_g_nm,
            use_eso_backbone=False,
            aftc_backbone=cfg_aftc,
            allocation=alloc,
            gate=default_v3_gate_config(eps_g_nm=eps_g_nm),
            supervisor=sup,
            residual_mode="policy",
        )
        return CCRController(sc_config, policy, cfg), False

    raise ValueError(f"Unhandled v3 arm_id: {arm_id!r}")
