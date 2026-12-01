# REFERENCES_V3.md — Verified Research Bibliography for CCR v3

**Integrity Rule (`AGENT_MISSION.md` §6.7):** Every citation below has been directly verified either against extracted full-text PDFs archived under [`papers/extracted/`](../../papers/extracted/) or via live web lookup against publisher/arXiv metadata. Zero citations, DOIs, volumes, or page numbers have been fabricated or guessed from memory. Any future unverified candidate must be explicitly tagged `UNVERIFIED` until checked.

---

## 1. Adaptive Fault-Tolerant Attitude Control (`A8_aftc` & Backbone Context)

1. **Xiao, B., Hu, Q., & Zhang, Y. M. (2012).** "Adaptive Sliding Mode Fault Tolerant Attitude Tracking Control for Flexible Spacecraft Under Actuator Saturation." *IEEE Transactions on Control Systems Technology*, 20(6), 1605–1612. DOI: `10.1109/TCST.2011.2169796`. *(Verified via web lookup; basis for rigid-body `eta = 0` adaptive sliding-mode law in [`aftc.py`](../../codes/v3/src/adcs/control/classical/aftc.py).)*
2. **Cai, W., Liao, X. H., & Song, Y. D. (2008).** "Indirect Robust Adaptive Fault-Tolerant Control for Attitude Tracking of Spacecraft." *Journal of Guidance, Control, and Dynamics*, 31(5), 1456–1463. DOI: `10.2514/1.31158`. *(Verified via web lookup; indirect adaptive bound-estimation + projection structure.)*
3. **Xiao, B., Hu, Q., Wang, D., & Poh, E. K. (2013).** "Attitude Tracking Control of Rigid Spacecraft With Actuator Misalignment and Fault." *IEEE Transactions on Control Systems Technology*, 21(6), 2360–2366. DOI: `10.1109/TCST.2012.2237403`. *(Verified via web lookup; rigid-body RW fault accommodation.)*
4. **Xiao, B., Hu, Q., & Zhang, Y. M. (2015).** "Finite-Time Attitude Tracking of Spacecraft With Fault-Tolerant Capability." *IEEE Transactions on Control Systems Technology*, 23(4), 1338–1350. DOI: `10.1109/TCST.2014.2364124`. *(Verified via web lookup; finite-time sliding-mode attitude FTC comparison context.)*

---

## 2. Run-Time Assurance, Control Barrier Functions & Simplex Filtering (`A9_rl_rta` & Safe Architecture)

5. **Ames, A. D., Xu, X., Grizzle, J. W., & Tabuada, P. (2017).** "Control Barrier Function Based Quadratic Programs for Safety Critical Systems." *IEEE Transactions on Automatic Control*, 62(8), 3861–3876. DOI: `10.1109/TAC.2016.2638961`. *(Verified via web lookup; continuous-time CBF-QP formulation used in [`rta.py`](../../codes/v3/src/adcs/control/safety/rta.py).)*
6. **Hobbs, K. L., Mote, M. L., Abate, M. C. L., Coogan, S. D., & Feron, E. M. (2023).** "Runtime Assurance for Safety-Critical Systems: An Introduction to Safety Filtering Approaches for Complex Control Systems." *IEEE Control Systems*, 43(2), 28–65. DOI: `10.1109/MCS.2023.3234380`. *(Verified via web lookup; safety filtering taxonomy, Simplex vs active-set CBF-QP.)*
7. **McQuinn, C.-K., Dunlap, K., Hamilton, N. P., Wilson, J., & Hobbs, K. L. (2024).** "Run Time Assurance for Simultaneous Constraint Satisfaction During Spacecraft Attitude Maneuvering." *IEEE Aerospace Conference*. DOI: `10.1109/AERO58975.2024.10521346`. *(Verified via web lookup; spacecraft attitude CBF/RTA constraints on rate, pointing, and RW momentum.)*
8. **Dunlap, K., Hibbard, M., Mote, M. L., & Hobbs, K. L. (2022).** "Comparing Run Time Assurance Approaches for Safe Spacecraft Docking." *IEEE Control Systems Letters*. DOI: `10.1109/LCSYS.2021.3135260`. *(Verified via web lookup; explicit vs implicit RTA comparison.)*
9. **Dunlap, K., Bennett, K., van Wijk, D., Hamilton, N., & Hobbs, K. L. (2024).** "Run Time Assured Reinforcement Learning for Six Degree-of-Freedom Spacecraft Inspection." *AIAA*, DOI: `10.2514/6.2024-4935` (`arXiv:2406.11795`). *(Verified via web lookup; RL + RTA safety-filter training & deployment.)*
10. **Sha, L. (2001).** "Using Simplicity to Control Complexity." *IEEE Software*, 18(4), 20–28. DOI: `10.1109/MS.2001.936213`. *(Verified via web lookup; seminal Simplex architecture for deterministic backup switching.)*

---

## 3. Residual Reinforcement Learning, Asymmetric Actor-Critic & Spacecraft RL

11. **Johannink, T., Bahl, S., Nair, A., Luo, J., Kumar, A., Loskyll, M., Ojea, J. A., Solowjow, E., & Levine, S. (2019).** "Residual Reinforcement Learning for Robot Control." *IEEE International Conference on Robotics and Automation (ICRA)*. DOI: `10.1109/ICRA.2019.8794127`. *(Verified via web lookup; residual `u = u_classical + tau_rl` architecture.)*
12. **Haarnoja, T., Zhou, A., Abbeel, P., & Levine, S. (2018).** "Soft Actor-Critic: Off-Policy Maximum Entropy Deep Reinforcement Learning with a Stochastic Actor." *ICML 2018*, PMLR 80, 1856–1865 (`arXiv:1801.01290`). *(Verified via web lookup; base SAC algorithm.)*
13. **Pinto, L., Andrychowicz, M., Welinder, P., Zaremba, W., & Abbeel, P. (2018).** "Asymmetric Actor Critic for Image-Based Robot Learning." *Robotics: Science and Systems (RSS) 2018*. DOI: `10.15607/RSS.2018.XIV.008` (`arXiv:1710.06542`). *(Verified via web lookup; basis for `A10b_asym_critic` privileged critic + onboard actor.)*
14. **Yang, S., Jin, L., & Rao, J. (2025).** "Reinforcement learning based attitude fault-tolerant control of spacecraft with unknown system model." *Journal of the Franklin Institute*, 362, 107741. *(Verified from local extracted text under `papers/extracted/`.)*
15. **Lu, W., Zhuang, H., Geng, Z., et al. (2026).** "Safe reinforcement learning based agile satellite attitude control for non-cooperative target tracking with operation constraints and actuator faults." *Aerospace Science and Technology*, 168, 111238. *(Verified from local extracted text under `papers/extracted/`.)*
16. **DLR / TU Darmstadt (2024).** "Adaptive satellite attitude control for varying masses using deep reinforcement learning." *Frontiers in Robotics and AI*, DOI: `10.3389/frobt.2024.1402846`. *(Verified from local extracted text under `papers/extracted/`.)*

---

## 4. Machine Learning Design Assurance, Astrodynamics Simulation & Statistical / Rare-Event Verification

17. **ECSS (2024).** *ECSS-E-HB-40-02A: Space Engineering — Machine Learning Handbook*, 15 November 2024. *(Verified from local extracted text under `papers/extracted/`. Note: `ECSS-E-HB-40-02A` is an informative handbook, not a normative standard; zero compliance claims implied.)*
18. **EASA & Daedalean AG (2019–2020).** *Concepts of Design Assurance for Neural Networks (CoDANN)* (IPC Extract, May 2019–Feb 2020). *(Verified from local extracted text under `papers/extracted/`; ML assurance & OOD/run-time monitoring framing.)*
19. **Kenneally, P. W., Piggott, S., & Schaub, H. (2020).** "Basilisk: A Flexible, Scalable and Modular Astrodynamics Simulation Framework." *Journal of Aerospace Information Systems*, 17(9), 496–507. DOI: `10.2514/1.I010762`. *(Verified via web lookup; secondary physics backend in `.venv_bsk`, Basilisk `2.12.2`.)*
20. **Agarwal, R., Schwarzer, M., Castro, P. S., Courville, A. C., & Bellemare, M. G. (2021).** "Deep Reinforcement Learning at the Edge of the Statistical Precipice." *Advances in Neural Information Processing Systems (NeurIPS)*. DOI: `10.48550/arXiv.2108.13264`. *(Verified via web lookup; IQM, stratified bootstrap CIs, and performance profiles.)*
21. **Au, S.-K., & Beck, J. L. (2001).** "Estimation of small failure probabilities in high dimensions by subset simulation." *Probabilistic Engineering Mechanics*, 16(4), 263–277. DOI: `10.1016/S0266-8920(01)00019-4`. *(Verified via web lookup; subset simulation rare-event failure probability estimator for `V3-P7`.)*

---

## 5. Recursive Identification & Directional Forgetting (`OnlineCapabilityEstimator` Fix)

22. **Kulhavý, R. (1987).** "Restricted exponential forgetting in real-time identification." *Automatica*, 23(5), 589–600. DOI: `10.1016/0005-1098(87)90054-9`. *(Verified via web lookup; basis for rank-1 directional covariance forgetting in [`capability.py`](../../codes/v3/src/adcs/estimation/capability.py) preventing collinear bias-cancellation gain collapse under `D-29` / `AMEND-08`.)*
