# Cover Letter Draft — *Aerospace Science and Technology*

**To:** The Editor-in-Chief, *Aerospace Science and Technology* (Elsevier)  
**Date:** [Submission Date]  
**Manuscript Title:** *Capability-Gated Residual Reinforcement Learning for Fault-Tolerant Spacecraft Attitude Control: Precision–Robustness Trade-Offs and Conditional Bounded-Influence Verification*

Dear Editor-in-Chief,

Please find enclosed our original research manuscript entitled *"Capability-Gated Residual Reinforcement Learning for Fault-Tolerant Spacecraft Attitude Control: Precision–Robustness Trade-Offs and Conditional Bounded-Influence Verification"* for consideration as a full-length research article in *Aerospace Science and Technology*.

Deploying deep reinforcement learning inside safety-critical spacecraft attitude fault-tolerant control (AFTC) remains limited by unquantified out-of-distribution (OOD) behavior, reactive torque chatter in barrier/shield wrappers, estimator covariance windup, and misattribution between learning layers and underlying classical flight loops. To address these gaps cleanly, this manuscript presents and pre-registers an empirical, analytical, and embedded processor-in-the-loop (PIL) study of a capability-gated residual Soft Actor-Critic (SAC) controller layered over a linear-quadratic regulator, extended state observer, multiplicative extended Kalman filter, and Kulhavý (1987) directional-forgetting capability estimator across a 100 kg three-axis spacecraft subject to simultaneous reaction-wheel, magnetorquer, and star-tracker faults.

Across 99,206 locked simulation episodes, live Basilisk 2.12.2 cross-validation, adversarial falsification, and dual-target PIL evaluation at 5 Hz on an STM32H563 (ARM Cortex-M33) microcontroller and a PREEMPT_RT Linux Raspberry Pi 5 single-board computer with emulated sensors and actuators, our work establishes four bounded findings:
1. Under explicit operating assumptions, the gated residual policy achieves 100.00% (6,876/6,876) compliance with a closed-form discrete-time per-episode bounded-influence invariant (`<= 3.15%` bound utilization).
2. Adversarial falsification uncovered bias-cancellation covariance windup under legacy scalar forgetting, which Kulhavý rank-1 directional forgetting removes in evaluated conditions; causal factor isolation demonstrates that OOD survivability relative to adaptive sliding-mode FTC originates in the classical backbone and directional-forgetting estimator rather than learning itself.
3. Gated residual SAC preserves that backbone survivability while preventing the 4× torque chatter and 25%–75% adversarial replay crashes of unconstrained and CBF-filtered RL, yielding reproducible yet sub-noise-floor (`0.012°–0.019°`) in-distribution pointing refinement alongside a `4.49 s` settled-recovery trade-off.
4. Dual-target PIL verification confirms sub-`1.7e-5°` cross-target numerical parity (`0` LoC flips), `0.194%` MCU and `0.047%` SBC measured compute margins relative to the `200 ms` step, and transparent small-sample fault recovery and sensor/actuator realism characterization (`n = 15` scenarios per cell, where no residual-vs-backbone difference was detectable under emulated non-idealities).

This manuscript represents original unpublished work, is not under consideration elsewhere, has been approved by all authors, and has all conflicts of interest declared. Suggested reviewers and final author/affiliation identifiers will be supplied upon final portal entry by the corresponding author.

Thank you for your time and consideration.

Sincerely,

**[Author Name]** (Corresponding Author)  
**[Co-Author / Supervisor Name]**  
[Department / Aerospace Engineering Faculty Placeholder]  
[University Name Placeholder]  
[Institutional Email Placeholder]
