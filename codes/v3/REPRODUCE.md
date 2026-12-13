# CCR v3 Zero-Resimulation Reproducibility Guide (`V3-P12`)

This document describes how to verify all **E-42** confirmatory statistics, hypothesis tests, tables, and paper figures deterministically from archived experiment CSVs/JSONs without running any closed-loop simulations or accessing locked test distributions.

---

## 1. Verified Execution Environments

| Environment | Interpreter | Core Packages | Lockfile | Purpose |
|---|---|---|---|---|
| Primary analysis & simulation | Python `3.14.6` (`Windows-11-10.0.26300-SP0`) | `torch 2.11.0+cu128`, `numpy 2.5.0`, `scipy 1.18.1`, `pandas 3.0.3`, `matplotlib 3.11.2`, `pytest`, `mypy`, `ruff 0.16.9` | [`requirements-lock.txt`](requirements-lock.txt) | Confirmatory re-analysis, figure/table regeneration, C2/C3/C4/C6 host tooling |
| Isolated Basilisk (`H8` / SIL) | Python `3.11.15` (`.venv_bsk`) | `Basilisk 2.12.2` (`37` frozen packages) | [`requirements-bsk-lock.txt`](requirements-bsk-lock.txt) | Sim-to-sim (`E-41`) and C6 Basilisk UDP lockstep harness (`PIL` bridge) |

> [!IMPORTANT]
> Keep the main Python environment and `codes/v3/.venv_bsk` strictly separated. Never modify `codes/v1/` or `codes/v2/` (`git diff --quiet v2-final -- codes/v1 codes/v2` must return exit code `0`).

---

## 2. One-Command Reproducibility & Verification Commands

Run from repository root (`E:\Education\Master\Final_Project`) or `codes/v3/`:

### 2.1 Full Confirmatory + Figure/Table SHA-256 Verification (Zero Resimulation)

```powershell
python codes/v3/scripts/reproduce_analysis.py
```

- **What it verifies:**
  1. All **12** frozen files in [`P10_SEALED_MANIFEST.json`](docs/p10_prep/P10_SEALED_MANIFEST.json) match their sealed SHA-256 digests (`sealed=12/12`).
  2. `git diff --quiet v2-final -- codes/v1 codes/v2` exits `0` (`v1_v2_clean=True`).
  3. Re-runs the frozen [`analyze_v3_confirmatory.py`](scripts/analyze_v3_confirmatory.py) (`B = 5,000` cluster bootstrap) on archived `E-42` CSV cohorts (`test_ID_ctrl`, `test_OOD_ctrl`, `stress_ctrl`, `pooled_ID_OOD_probe_h7_4`) into a temporary directory and checks exact parity against `E042_p11_confirmatory/analysis_official/`.
  4. Regenerates all **10** PNG figures (`docs/paper/figures/`), **5** CSV+Markdown table pairs (`docs/paper/tables/`), and [`FIGURES_INDEX.md`](docs/paper/FIGURES_INDEX.md) via [`generate_paper_artifacts.py`](scripts/generate_paper_artifacts.py).
  5. Compares every generated SHA-256 digest against [`REPRO_HASHES.json`](REPRO_HASHES.json) and exits non-zero on any mismatch.
- **Measured runtime (`2026-12-10`, Windows 11, `--write-hashes` + verify):**
  - `reproduce_analysis.py --write-hashes`: `~4.4 min`
  - `reproduce_analysis.py` (verification pass): `~4.1 min` -> `REPRO_OK: sealed=12/12 | confirmatory=4/4 | paper_artifacts=20/20 + figures_index exact SHA-256 match.`

### 2.2 Fast Figure & Table Regeneration Only

```powershell
python codes/v3/scripts/generate_paper_artifacts.py
```

- **Measured runtime:** `~17 s` -> `Generated 20 paper artifacts (10 figures + 5 CSV/MD table pairs) and updated FIGURES_INDEX.md with zero simulation.`

### 2.3 Opt-In Dev Simulation Pipeline Health Check (Strictly Non-Confirmatory)

```powershell
python codes/v3/scripts/reproduce_analysis.py --resimulate-dev
```

- Executes **5** `val`-split smoke episodes (`seeds 8490..8494`: `nominal`, `bias_stiction`, `partial_eff`, `combined`, `mismatch`) for `A10_ccr_v3` and `A7Z_zero_residual` using `A10a_clean_obs/seed_90001`.
- Never touches locked `test_ID` / `test_OOD` / `stress` / `test_reserve` or quarantined seeds `100..109` (and disjoint from `E-43` engineering seeds `8500..8999`).

---

## 3. Sealed Protocol Manifest (`P10_SEALED_MANIFEST.json`, `12/12`)

| Sealed File | SHA-256 Digest |
|---|---|
| `codes/v3/RESEARCH_PROTOCOL_V3.md` | `7cd680b59483b65f9e20c0034eb645a8e51aab68653016ef78baf6155a6eb866` |
| `codes/v3/PROTOCOL_AMENDMENTS.md` | `840e8b8f66df9f6607fd64cd3aae263d2ebb45ea07b123e711395b57d89b1b63` |
| `codes/v3/spacecraft_config.yaml` | `712d3eb7739aa2492af434ddbf3a161ec298be3e9796be75d2f1981b9b72f496` |
| `codes/v3/scripts/analyze_v3_confirmatory.py` | `ffa4fd5b10cf2bceb7d1b57012a44f15c895defb17a350732bd15ab7e48b3b73` |
| `codes/v3/scripts/run_falsification.py` | `527ef47faaa69f7bbbaf6fdacf5d26815b0324aa0514f84986ef8694b0f905df` |
| `codes/v3/scripts/unlock_test.py` | `3af1b44bc992d40943192d44b677cca011f0186b18de2c4bf905ec5ef347cdf4` |
| `codes/v3/src/adcs/faults/space.py` | `2b723d305e8629a13c17272f9f86d3cfcb6acd3ec148689710ed5aba0f08ac9d` |
| `codes/v3/src/adcs/evaluation/feasibility.py` | `e36bf27cfabe2c8f1ef3d214046ceb9464fbd7f28e7d48058b1d9be97ad4a80f` |
| `codes/v3/src/adcs/evaluation/metrics.py` | `25196b3c8ea26fa2c71d42b2fc0f2e270bb353ea0cdabadae25270bd12a88a4d` |
| `codes/v3/src/adcs/evaluation/confirmatory.py` | `c2e2e94c079a4b3baa8d3abffc33bc582210bb55191f3cb829cf56eb21f5b6d7` |
| `codes/v3/src/adcs/estimation/capability.py` | `364ade0efa54a6ea35fc6b65143c301ad8a92e8a0e64f505a0d3f34e3cf2a6dc` |
| `docs/research/P11_PREDICTIONS.md` | `305f2cd7c86b22ffed141d6050f2fd57f6d5b0ad35fc9a11b174a7db73ab5ea4` |

- **Governance Unlock Provenance (`docs/research/TEST_UNLOCK.json`):** `73f887f1ea451853ec7e5744c7f8b8922194d89f24723cc771befefde4d33cb4` (committed in `V3-P12 errata`).

---

## 4. Out-of-Repo `.pt` Checkpoints & In-Repo `.npz` Manifest (`80` Policies)

Full PyTorch actor-critic training checkpoints (`policy_checkpoint.pt`, `77.09 MB` across `80` runs = `10` trained arm configurations × `8` seeds `90001..90008`) are kept outside the Git repository to maintain a lightweight codebase, while every inference actor matrix (`policy_weights.npz`) is tracked inside `codes/v3/experiments/E040_p8_kulhavy_retrain_and_fresh_val/checkpoints/`:

- **Primary external `.pt` root:** `C:\Users\ASUS\.gemini\antigravity-cli\brain\ec1020f2-2d97-4876-8a3e-759715606be8\scratch\v3_p8_pt_checkpoints\E040\<arm_dir>\seed_<seed>\policy_checkpoint.pt` (note: `A6_rl_oracle_gate` reuses bit-identical pre-fix `E-38` `.pt` weights under `D-29 Go-B`).
- **Off-site backups:** `C:\Users\ASUS\OneDrive\Master_Final_Project_v3_final_backup` (`84/84` SHA-256 verified files: `80` `.pt` checkpoints, `deploy` artifacts, and post-release git bundle) and GitHub `origin` (`git@github.com:porya-zarei/Master_Final_Project.git`; repository privacy to be confirmed via GitHub web settings since `gh` CLI is unavailable offline).
- **Same-machine different-volume backups:** `D:\Master_Final_Project_v3_final_backup` (`84/84` SHA-256 verified) and `E:\Education\Master\Final_Project_Backups\v3_e40_pt_checkpoints_backup\E040` + `Master_Final_Project_pre_freeze_v3.bundle` (same physical host; not cold-storage isolated).
- **External cold-storage TODO:** Researcher action item to mirror `v3_final_backup` onto a physically disconnected external USB/NVMe drive.

| Arm | Seed | External `.pt` SHA-256 | In-Repo `policy_weights.npz` SHA-256 |
|---|---|---|---|
| `A10_ccr_v3` | `90001` | `c10190c723db9d51fe99421b827d2c3ee02e806eb5f56f89a379cae7a8d2e402` | `b0d48c6d20d5a37a184b70c62dd4121b54fadb2f269b093343a4f89fd1448470` |
| `A10_ccr_v3` | `90002` | `68ba16645b3e2f2e7ae694997535d6286a0cacc02947738080465e3684213c61` | `63f75bb197d81defff77405e9e47867d514778434cab8816863717208755db14` |
| `A10_ccr_v3` | `90003` | `24e88022c754a3f733a96b2f54f486ab4b03eb585e6765bb60e1423d3911991d` | `a630f731634a45bd95e873f3366a58f68331b358fbbf87e6b57af3044f8f6a06` |
| `A10_ccr_v3` | `90004` | `6caf006cd227b3a636dea75231747cd368a7345252fde81d669df684e985a9dc` | `b7d3e11f35f1b0e5d0e525cc6341702254eec8bd21b01b4420c09dbef07b02fa` |
| `A10_ccr_v3` | `90005` | `6a6c993df18559719e7da3e026330b7138623299ecbf24b6642e9d44c9ab7c69` | `ccb572a3799e1f7224022777b28ec435b6d5bcf760bd7c54b711ae41e837e00b` |
| `A10_ccr_v3` | `90006` | `c575fbb7a3d8b271ca8c309995e0d5a3da6c0047b62f8ec454c8348e32b8f285` | `0e2b827f1f7dd5bd24585f2abc6b7f562d3328cc833df5e9226f0b342c04a0b4` |
| `A10_ccr_v3` | `90007` | `0d85ffd967968cb2675f02eeeda30af2a2f025566ad3044b898a3097553ae816` | `72a1db6e4565b9c12c58ad9e9e5856c66d4a553359b76c4e1610625c52ed228e` |
| `A10_ccr_v3` | `90008` | `6302b91a4383f168603c94509f4255c0758ae1ce05e52825234f2b9f1683c6c9` | `cc905661bee49f3a267fb93b2b8dda3a66da261b3a60f3db4f4d6756235999c3` |
| `A10b_asym_critic` | `90001` | `9f1ec4782671874014589ea3bbc456ae3d95b47dffc28344451faa70403030e5` | `4be9bc9b5b413f32d0257636178628ce94dcaa3c2db5c7b3dcf8c8c2e5b81301` |
| `A10b_asym_critic` | `90002` | `e9660434df71f4189f2bca18aba613f5bcc0e6ecfca276318ddf016b4b5dfff0` | `e5a79d6412d54ded25f071ddb9a6e006d74910608564f6601ebb77cdc3d558fd` |
| `A10b_asym_critic` | `90003` | `fd5438be5618a0505d357c01c69fb6f5b2be69710835b89da5095abcf0f02f5f` | `85dc43b0f44a7c850a8a7f2fb39d32f809f89f1aa72164989a0e78820ce5397f` |
| `A10b_asym_critic` | `90004` | `73913e77fe931f6f74da28d8fc52d61fb54fc1d54439e8d666b9aaa6be6a602f` | `306bc402b517c4c0843665415e63821cbb1976bc135dbbdf64a62fb62d8b8c88` |
| `A10b_asym_critic` | `90005` | `02085ed28bf3dd5d23bd08d44784ecf1ed0600bb28d9c26525c2ad5b78f0fafc` | `faa51d4fe584f849d08eaede87ede4f87883fa01cf4f2c8dfb3e0b07abfea033` |
| `A10b_asym_critic` | `90006` | `48cc18e998849deb465e791a242e5ad9b170b54ec2c82892aef2a043713da60d` | `cb4fff909289e3a4be912df6d1edb343ffe6debf4e515ee89de9f75b295588c3` |
| `A10b_asym_critic` | `90007` | `ce0efa7b6b1172c3218d0f8d21b6a4d61ffb380c2af92cd54cf1eaf66d24cab5` | `d394faa12100098f09fe8c36ef883a8cc5fea1efb1c3d91765dce7d5c7d71052` |
| `A10b_asym_critic` | `90008` | `c5713208ca566b9c7c656f9aa5707a914f5890009e7a32dc341a3127ae40f615` | `0631238665ff440df21377d0855c7ebb21c9707011b052df4eb92c617e85004a` |
| `A4_unstructured_rl` | `90001` | `7e2a453c0ded2b0f640c2806b9d6c5b142fbe23f600da656c330e65d5efda7b0` | `9e5af79027888028484467b28e3caf97b039078151fbd08e6848c99ae7d0d619` |
| `A4_unstructured_rl` | `90002` | `8e6aa47843b6e50e46a1822c0120584b26a75a3983ffd178e013e63785a7b93e` | `96096ec9661e24304e246cc412a8903ec91e07f050b4ac66172db2255d6b09d1` |
| `A4_unstructured_rl` | `90003` | `c413e05e33170d4ee31211cfd31685e30de1bff931910fdbd9f609e3ce864cc4` | `2ec9bed40437eca55858546d24e04e72a4dcd6ab6907071149c891a33f6b7f55` |
| `A4_unstructured_rl` | `90004` | `080a5d20ebd79b401770325546360de0ac2e073b8088000eb2302c76cd9e0228` | `4dd9a51e85dc383a9bf8a7f59b2f39f14fb6f9f3faaa21bdf780b487d8700544` |
| `A4_unstructured_rl` | `90005` | `7bdb8e8a4a328ce017afcc0d946c317f3f6fafdfd637938694ac386490517254` | `aa7ce8a423541c52484d093cd1b01f3aff39ced98a11898820b294eeb0fb7ef2` |
| `A4_unstructured_rl` | `90006` | `a66dc010c50829a772242583407d035e31c36ae66d458f1c91ea2cbd9d96fb9b` | `66c6f453f8ddabeb663210559872994f66e337a4e6ad4c95b364ea7d302725d6` |
| `A4_unstructured_rl` | `90007` | `4fb004a05e7a37748f4d4276c643d7be7fb26c87af7a7dd348036b7acfcbb269` | `606a924571172eaed46a3ea0ab02febe87b3b44f99d2417955ee60d733c9971c` |
| `A4_unstructured_rl` | `90008` | `6bdfbef14997f059efb71598d11787af612e9d6bfaaf250d837bebf7f0995bbc` | `1a0aaa478b83a6d04fcafce5114554a719cfa17d995d23034ec167056b9f6582` |
| `A4_unstructured_rl_eps0.06` | `90001` | `621f029dc61acaf3ba5ccc6d5962b55a650e0f0b07080a1a9c950eea4aa8bfd1` | `b148ed78660ec2ecc64d095bcc6406801463282dbfbe6133203540553b8e723e` |
| `A4_unstructured_rl_eps0.06` | `90002` | `8c36b284e532f23ea908cfe7356c4134c5ec04a80bcdc90e2be4bda88527a0cf` | `b0432ca8242c9a5211954db9be875dc878ead87ec6099804cba7daf1dae48897` |
| `A4_unstructured_rl_eps0.06` | `90003` | `8510d707429211e10374259dfb7585ec2aac2d2a0659319f72093fedb539b5fb` | `2920551df3011a35179e4b7535fcc9a0337a13517ec25264a9b25cdcbe3032a4` |
| `A4_unstructured_rl_eps0.06` | `90004` | `75645e2e78dcc80c90231c73793064ab2e4889185a903121c12facd0c6f790f1` | `df11fb9452e08d4630c386a601df73e915dbac2c8b7f116261b6bf3f7aa8ead3` |
| `A4_unstructured_rl_eps0.06` | `90005` | `a3224cca917b5aece26b0a0a2e0c578a8bb5c31636aca5f2d91153274caf9b96` | `f6c1ed6ad40a05104fdccaf44753057bb2f82ff4bb626b5934af5098019592ff` |
| `A4_unstructured_rl_eps0.06` | `90006` | `af99f23bb1de2de83a13d09baa709be88c02072266d0005cecd5acabdea39ffd` | `3a52572d5763901eaadb86dad6e4ac63568060dcd9499ac3b68b646e79844232` |
| `A4_unstructured_rl_eps0.06` | `90007` | `fc1acdd6ee2b3dabd878885e17a0a14f50f5857ffa15a38ce914918c555600ac` | `2443db3f2890ef6119ca3e8312dc21dbcd3210174749c975f820cee0639c5dfc` |
| `A4_unstructured_rl_eps0.06` | `90008` | `75d637383be7017a30ef533f2e6ac8d5d6852f2fdd0961df256862dc1dc124d6` | `913d84e14e53fd480dcf4bbc2512d4992a9fe94c60d4754e51e89c264da1a1eb` |
| `A6_rl_oracle_gate` | `90001` | `4421e2e16ba2966565ba1fd3aa706ed7e8f3f61d46d8f29d21cd2adf675f3800` | `1c154f5bb390200a39d4c1d599b8034b42bc7a342cd71605012fd3dd9643c927` |
| `A6_rl_oracle_gate` | `90002` | `3b67ebdb7904ba6affdfe10a20bd40d162b3a8f85cda35f3b4c4d044cd649b25` | `ee41b407039012c8b5e4840b5294e9810ed14acd45bf3723740a9589d6123a14` |
| `A6_rl_oracle_gate` | `90003` | `c6052f03807da1c61138d5b57714d0f221e1d0d67e9f5efca43e81e0ee0b43fa` | `35d713f8b8071cd3b724796fc2f2dc0af60c6abb8c42522c183320eea0715f91` |
| `A6_rl_oracle_gate` | `90004` | `7270539be787f5be6d0972c9d51649ec6d9ea25b37e094ef77192370139685ba` | `e841b08cffd1d6adf12554bb4c2bafa0615cb32febaa554da2ad84f5fa4fd6f9` |
| `A6_rl_oracle_gate` | `90005` | `17ae75303ab66789da3111ca3ba5aee630ef566a7bf428cb513a39aab10110dc` | `0802c4a7e1b5af44a81998fc298e5f2de1bb130cbc542a1410b1a7c18b9dc26d` |
| `A6_rl_oracle_gate` | `90006` | `b6a52cef6ad5850cd23e5db0f8f5302546b3cf050e0e8417ef91f14bf54a3860` | `63a15efaf469f101c7c1aaae0114335ad54e75c781798a395854b737c1062b8a` |
| `A6_rl_oracle_gate` | `90007` | `99eaa9b98ba71b004afc89633fc678783db552c683e84eb3cd60ad8955b72297` | `c8a4714fcb02639df53c332bd0487e6c1e53f3770d74fd1e2745b3c4206b7f10` |
| `A6_rl_oracle_gate` | `90008` | `a9ab4c64865010422fd571b5fc528547519c6b695f8f27c7d0109d1bbbad5c6a` | `254f834e75309387421c50e3db723e9a8ece698019e8414062349acfd82d2bf9` |
| `A9_rl_rta` | `90001` | `282057df61412e1680c3668ed4939c732fb64a3801b4b203410ae094d244b4dc` | `060dd04a814fe659040f004f3bfe577fe96507c3a1899b8d5d745e163e0c4804` |
| `A9_rl_rta` | `90002` | `aade6a0cb15328baf22cce84c364b7b7daed11e0c8afadcd4218ef0e8c61ff23` | `cc5f717d229318337e1ed62a3dfa573b8aa8d2b39e3d41566d2a383173dcce8d` |
| `A9_rl_rta` | `90003` | `32e5db802210325779b7cce1f4692c21de39b960bd8e244af10cc48863b2772e` | `04336a4d9c3c448ec6b0056eedde3e08018f539cdf29a3df5b1b44ed33c0904a` |
| `A9_rl_rta` | `90004` | `16cc499fb66b13404db362c79987c28cb372a112d96a35aff42a1cf3f71d738e` | `66bd150d16d057cd9f06308c4775b5d60acc2def3ab27aee6b3476e768fc23fc` |
| `A9_rl_rta` | `90005` | `db054deaf5eb3fbeb3ba86661802047d1cea74b4ba9618c8a682feed17ba500b` | `62c9e01f29e248c8a1d5e2ec5ca21288a3f1b16205449d3c68ed591a6d115a36` |
| `A9_rl_rta` | `90006` | `27881189f3f3d1a8987ffe8b8fca0d427fd50f999941d991652e45b8ee932d2d` | `6aa8759caf4595a53374abcdee35fa4a5f02e8028e7f0b7ebda1547e01a4bcc6` |
| `A9_rl_rta` | `90007` | `c3c359fd4bf998614fc71edfc269ea7bb11f2c942a595e42fe5b5483c165e604` | `503815bd7e61ed23530cdf6aba32c733a966df9b324910767a65ee292be7145a` |
| `A9_rl_rta` | `90008` | `d5e08f95f23ed409cfe6ba5dcb6fd92f0c29c353aa4e750054c6e4b05d1ddfbb` | `8e1680dbb88d0a20f98143cee353ede644428a4d9b927177ad84ac604c281e4a` |
| `A10-eps0.025` | `90001` | `d7e76b41b1cafd87410cd5976bbab1e356ae2dabf4e398d9e30b893af0e6a2c3` | `8efebc3a42b1516d9bcb39a47ecf96cab4ceded413b97df936a1c3083ecabeb9` |
| `A10-eps0.025` | `90002` | `95939bedd1ad204251ee6e0ff583d647aacb464351072a2a5f5dceb06aa0159f` | `fae523116b339956ef70929335d9f8e874a0b486926a4eee7d36d7c70a5e62f1` |
| `A10-eps0.025` | `90003` | `3d6ca73cc955ecd454855d5f65c65665c7d4d25aebd33746ebe5e040ea1c5b77` | `44e0048de11062a14f2dfca439d5c50123a1e79d9affd8e426faccbc5b7beecf` |
| `A10-eps0.025` | `90004` | `c0c1be0bd38d764adb3fe7c1ddf4ee32f4380b3ffde02ff02837ad28d410c879` | `c1b4c75a40d6bcf132dc01c378d6c458d094c45670f96deafd81fa4677c5a8e4` |
| `A10-eps0.025` | `90005` | `9a59bc84d50bb0aab0d33903e143589ec24c38b939fa4d39f4b06f7502ddae21` | `853816105777232ed7a43502e6de772a2364f7f08e445ded1ceadc9af36f9758` |
| `A10-eps0.025` | `90006` | `fbd4fe84f7284fb617ac79f86da0539dff8f99efe37822c26b3bbeaf1589848c` | `b9210b97bf5bc944b5845d8c76244edcf28deb1eb19ad862cca9ee7228174033` |
| `A10-eps0.025` | `90007` | `8576963f9bc77513ea0fea97c5a9fb18687c6ac0cb62413539e776e5cd2c800f` | `2aa462a8ca476a6b4d512de1600eae80dbda54abe724de3a72c0977aa6c1feaf` |
| `A10-eps0.025` | `90008` | `749e3dd3bc8860af3deeafa07e9483452f129ce0351f9f4208113a8764315122` | `647910db6b71e5b6cda1f42c7ba439ff4a2aa6ca585a4660e660ff757341f576` |
| `A10-lqr_backbone` | `90001` | `d1742c37b082f42c91146297c83a2aaa62d9ef3a56d273ade775957547c9d784` | `29af66d319ed051eb22c9858abbb310989745a712a37f66a74ec74d180058b55` |
| `A10-lqr_backbone` | `90002` | `75d5f9a0c6226ff4f7b42d2ef4b8594774f4032d920877d750b4b652d3cd9fe4` | `28294e6cdad331a5079827f740738198daf01e89672fe258e8818e73b0718a64` |
| `A10-lqr_backbone` | `90003` | `9340099cb50d9ca96796a0741199e474b4ece36b6d6645d682a9002e9f35ac4e` | `99d9f181abafaff816370e97147c8f7359521be1a69771c27254f6ff1e291cca` |
| `A10-lqr_backbone` | `90004` | `06a8af89a586c95fdceb76036748081b8a1cba021b49ceb11ef1410cf574629b` | `9933c06b6b61d814a1a27b559b2700ac2f39964e0b64c02dec8f359fa18a5f3c` |
| `A10-lqr_backbone` | `90005` | `caadda2f22c84b9286ffa5d1a6e77448783c8deb34668f46e5c583d3c567fed3` | `870204331cffebef7c09455e2015797214cdfef84c3fa31f222987a4d586e970` |
| `A10-lqr_backbone` | `90006` | `387915f497e0644181cac33ffc01e592405c4ddbd49718b4e65fca36f4eb6729` | `027b26d39020bece80cd8e801bdf7b85d67a07bfd068698e178e221c2f2f5764` |
| `A10-lqr_backbone` | `90007` | `96c55c61c2cade2d74ab89d13b3cdf60dd38893fcd57f4507715ffebab07c3f6` | `3bdfa7d7cfecfb1ec8f45a5ba3e992b6bd85c9093722a1c48a312e0cac55c4c3` |
| `A10-lqr_backbone` | `90008` | `441d4eb87457cfa55fd5ebd2a17a51d1a61ef6925132be77ec4ed6f681dd56ff` | `737d3cab08a33eec0baf84a50c71eea9f438c465e3209897ac7721a138fba06d` |
| `A10-noise_trained` | `90001` | `dd48d1b5866e9636cdea094a22ea7458f66dca53b4a2da42a4d286d43b6d2744` | `90f363cc85baeb08ac6d9f113a57d285151e4fb04085a89726371a42ca861222` |
| `A10-noise_trained` | `90002` | `83c367bfeba9887a9cf01164e53c3f559d533fd130e2f8797f744abc97cd58fb` | `31764e4a4b49d9e28aacab286451cae77e163526e2d27c8a810b3f6157161811` |
| `A10-noise_trained` | `90003` | `1d399988db4960747e8c3b08a1c85ae5a38259ff184089f77297e4555b9f82ba` | `530a1ece6c9187aaba5091b5c6fc1a95e3af4f88cb73255c4e0874505818bd52` |
| `A10-noise_trained` | `90004` | `f3d57740099a176981b47b1c75d722098487a217a56696db6680d70d6c2f3e91` | `89dfcd9ee50b319752995859c336bfb7cb2afc7dbd15f67d6b11a498f5b22de6` |
| `A10-noise_trained` | `90005` | `c5940b077246090fbf9fb078d3976500d486f9d04865058a231bed9cce81a809` | `aa7e661955fa334c94f5dd136756b7ac2ac3d70037c1ddffa663b77a33b8f3dd` |
| `A10-noise_trained` | `90006` | `468255a806cab008d7b2114e456a01c481ba4c1c0a1daf76c307f07ef6c0d5f4` | `83384e53f2a0dfb1c8faada268b2638e56977e5f45120c9eba8f9c3d783bd86c` |
| `A10-noise_trained` | `90007` | `17562eec6d844c2dc2a608b7ba1d2994181093420d7c985852a4e222b16bb186` | `7393c31e0916cf227472ae0c6ed0f7b06d6478b3774c53aa7373a2fe19f8f5ac` |
| `A10-noise_trained` | `90008` | `d9e22f89b2a8f53d8d82fd71b3fe2d2ab2a7f2bb568b673dbead2de1d91cf38b` | `6245cb2c89434e8b5cd38f0dbf03e22358b16d45956eafe100e52d64a1f465fd` |
| `A10-aftc_backbone` | `90001` | `02dd9efe2ecf6e34b827cdc1536a405ed49cece3b318f66110d60f2d8aad907e` | `be722a39c6fd6ce96311a24fe194be12733c9f7bbbd77ba6c9bfa273aca9ed2c` |
| `A10-aftc_backbone` | `90002` | `f9d38b313d3d57d63ae56c6342e1fc7880e62271f16ad6fd0c7a6893d994ec39` | `193ef4c0d788792a43f5e25d7b19c12cd90358d0951026114c9c3cd70e70aa11` |
| `A10-aftc_backbone` | `90003` | `9f94c40f9e06b7eae7cbfb55ff02eb0e1cfd593e99c1ec026b411645d07f8576` | `0bb45155029b49d94e23ceb9962d1233487599815e583968b50c6d832aa29b4b` |
| `A10-aftc_backbone` | `90004` | `f79774423ee59bb6ab411e6539038fec517702397b318ac62e4ebb36d16bbbcd` | `523827b2467ba81efd148c8879f79589165ef9ce8595a4d0459cddcb79540637` |
| `A10-aftc_backbone` | `90005` | `7756b25056f781024244219aa942aa629c2b3976ee51d8c327565ce1d7e09634` | `f76e95e07e844e2e52848716b848bbc2e8c7ce7ac77c89441fdfcc6f7595e7ae` |
| `A10-aftc_backbone` | `90006` | `aae513fbddeb0144ed78985fa4cc44885488485e4b8c65605af36f4bf6e3198f` | `74b6e5d830391382583864afd35de44c7a6fedf02d84f60ee464ca356a74e256` |
| `A10-aftc_backbone` | `90007` | `df4d1d32ab1d1db5c062e960f555cfd5ac4b1118a49fe414092d31995d0bef73` | `f01aecc7a1f8784168877a83272e448ad3d91831e3a9b41d644e232e885fcf0d` |
| `A10-aftc_backbone` | `90008` | `12c13d24ec6a44ca6ee45d52a5e2d70464658574b8b00128328bfb1218a229ee` | `73f3797af388b2cee122c64c046e89b1cbfd8768729badd5aea270f75921f862` |
