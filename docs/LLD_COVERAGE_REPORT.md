# LLD coverage report

Generated 2026-10-12 from the repository snapshot. The template remains unchanged.
Inventory contains 606 files after the documented exclusions; 139 Python files parsed; 69 class definitions and 1155 callable definitions in Python files; 3 notebooks with 9 class and 90 callable definitions.

## Source-module coverage

| Module | Python files | Classes | Callable definitions | LLD section |
|---|---:|---:|---:|---|
| Shared runtime contracts and infrastructure (`common`) | 13 | 9 | 52 | 3.2 |
| Vehicle runtime, IDS, replay, crypto, and response (`vehicle`) | 11 | 12 | 137 | 3.3 |
| Attack traffic and federated poisoning clients (`attacker`) | 4 | 3 | 24 | 3.4 |
| Federated server, aggregation, and attack detection (`fl_server`) | 6 | 3 | 37 | 3.5 |
| Training feature and model pipeline (`ids_gbt_tcn`) | 4 | 3 | 18 | 3.6 |
| Dataset acquisition, extraction, and preparation (`veremi_nextgen`) | 4 | 0 | 23 | 3.7 |
| Benchmark analysis, references, and dashboards (`benchmark`) | 43 | 11 | 325 | 3.8 |
| Automated conformance and regression tests (`tests`) | 51 | 28 | 525 | 3.9 |
| Repository-level entry points, notebooks, and operations (`tools`) | 3 | 0 | 14 | 3.10 |

## File-to-section inventory

| File | Purpose/coverage | LLD section | Status |
|---|---|---|---|
| `.claude/scheduled_tasks.lock` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `.claude/settings.local.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `8pagev2v.tex` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `attack classification info.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `Capstone208_Phase3_Review1.pptx` | Supporting presentation/document artifact; indexed, content not reproduced unless cited | 4.2 / Appendix B | Inventory only |
| `Capstone_Phase3_Review1_Completed.pptx` | Supporting presentation/document artifact; indexed, content not reproduced unless cited | 4.2 / Appendix B | Inventory only |
| `coordi_sybil/coord_collapse_off.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `coordi_sybil/coord_collapse_on.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `coordi_sybil/sybil_multi_identity.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `dash_v1/build.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `dash_v1/console_output_dashv1.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `dash_v1/dash_v1.live.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `dash_v1/dash_v1_A.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `dash_v1/dash_v1_B.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `dash_v1/down.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `dash_v1/rule_compare_A.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `dash_v1/RUN_PLAN.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `dash_v1/up_A.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `dash_v1/up_B.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `dash_v1/VERDICT_A.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `dash_v1/VERDICT_B.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `dataset download links.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `det_v1/build.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `det_v1/det_v1_A.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `det_v1/RUN_PLAN.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `det_v1/up_A.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `det_v2/build.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `det_v2/console_output_detv2.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `det_v2/det_v2.live.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `det_v2/det_v2_A.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `det_v2/det_v2_B.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `det_v2/down.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `det_v2/rule_compare_A.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `det_v2/RUN_PLAN.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `det_v2/up_A.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `det_v2/up_B.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `det_v2/VERDICT_A.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `det_v2/VERDICT_B.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `Docker_logs/docker-logs-attackNamesListError.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-calibrated_threshold_995_10_vehicle.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-calibrated_threshold_995_4_vehicle_noFL.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run1_v10_4Vehicles_Calibrated995_AfterFixes.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run1_v11_6Vehicle_Calibrated995.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run1_v12_6Vehicles_pinnedSybilDos.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run1_v13_6Vehicles_RPOpinned_ReplayAll_1.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run1_v14_6Vehicles_RPOpinned_ReplayAll_dtSender_1.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run1_v3.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run1_v4_failFLserver.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run1_v5_FLDelay_DiscardedMsgs.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run1_v6_10Vehicle_DefaultUnconstrained.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run1_v7_6Vehicles.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run1_v8_6Vehicles.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run1_v9_6Vehicle_StandardCalibration.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run2_v11_4Vehicle_2Attacker_Calibrated995.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run2_v13_6Vehicles_RPOpinned_ReplayAll_2.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run2_v14_6Vehicles_RPOpinned_ReplayAll_dtSender_2.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run2_v5_Unconstrained_8CPU.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run2_v8_6Vehicles.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run2_v9_6Vehicles_Calibrated995.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run3_v5_Default_1CPU.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `Docker_logs/docker-logs-run3_v8_6Vehicles.csv` | Recorded Docker runtime/verdict CSV; evidence mapped to benchmark results | 3.8, 4.2 | Experiment artifact indexed; cited measurements documented |
| `documentation readme.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/analysis.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/build.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `final_anchor_001/capture.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `final_anchor_001/checks/001_t00600s.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/checks/002_t01200s.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/checks/003_t01800s.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/checks/004_t02400s.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/checks/005_t03000s.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/checks/006_t03600s.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/checks/007_t04200s.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/checks/008_t04800s.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/checks/009_t05400s.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/checks/010_t06000s.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/checks/011_t06600s.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/checks/012_t07200s.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/compose.config.yml` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `final_anchor_001/compose.ps.txt` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `final_anchor_001/container_env.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/dashboard.pip.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/dashboard.state.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `final_anchor_001/dmesg.oom.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/docker.info.txt` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `final_anchor_001/docker.version.txt` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `final_anchor_001/down.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `final_anchor_001/env.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/final_anchor_001.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `final_anchor_001/final_anchor_001.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `final_anchor_001/host.cpu.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/host.disk.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/host.mem.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/host.uname.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/image_created.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/images.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/naming_drift.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/oom.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/README.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/RUN_PLAN.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/stats.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `final_anchor_001/up.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `final_anchor_001/VERDICT.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `Final_run/console output.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `Final_run/runf2/analysis.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `Final_run/runf2/ANALYSIS.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `Final_run/runf2/build.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `Final_run/runf2/compose.config.yml` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `Final_run/runf2/container_env.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `Final_run/runf2/preflight.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `Final_run/runf2/RUN_INFO.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `Final_run/runf2/runf2.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `Final_run/runf2/runf2.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `Final_run/runf2/up.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `Final_run.zip` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `fullsweep/sweep_h75_baseline/console_output_blacklistgrid.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `fullsweep/sweep_h75_baseline/console_output_h75fullsweep.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `fullsweep/sweep_h75_baseline/highway_7_10v_0.25p_constrained.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `fullsweep/sweep_h75_baseline/highway_7_10v_0.25p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `fullsweep/sweep_h75_baseline/highway_7_10v_0.50p_constrained.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `fullsweep/sweep_h75_baseline/highway_7_10v_0.50p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `fullsweep/sweep_h75_baseline/highway_7_10v_0.75p_constrained.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `fullsweep/sweep_h75_baseline/highway_7_10v_0.75p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `fullsweep/sweep_h75_baseline/highway_7_20v_0.25p_constrained.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `fullsweep/sweep_h75_baseline/highway_7_20v_0.25p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `fullsweep/sweep_h75_baseline/highway_7_20v_0.50p_constrained.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `fullsweep/sweep_h75_baseline/highway_7_20v_0.50p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `fullsweep/sweep_h75_baseline/highway_7_20v_0.75p_constrained.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `fullsweep/sweep_h75_baseline/highway_7_20v_0.75p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `fullsweep/sweep_smoke/console_output_smoketest.txt` | Test source/fixture documentation and conformance scope | 3.9 | Inventory coverage |
| `fullsweep/sweep_smoke/highway_7_10v_0.25p_constrained.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `fullsweep/sweep_smoke/highway_7_10v_0.25p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `fullsweep/sweep_strength/console_output_sweepstrength.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `fullsweep/sweep_strength/sweep_strength_0.01/highway_7_10v_0.25p_constrained.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `fullsweep/sweep_strength/sweep_strength_0.01/highway_7_10v_0.25p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `fullsweep/sweep_strength/sweep_strength_0.037/highway_7_10v_0.25p_constrained.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `fullsweep/sweep_strength/sweep_strength_0.037/highway_7_10v_0.25p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `fullsweep/sweep_strength/sweep_strength_0.1/highway_7_10v_0.25p_constrained.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `fullsweep/sweep_strength/sweep_strength_0.1/highway_7_10v_0.25p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `fullsweep/sweep_strength/sweep_strength_0.3/highway_7_10v_0.25p_constrained.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `fullsweep/sweep_strength/sweep_strength_0.3/highway_7_10v_0.25p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `fullsweep/sweep_strength/sweep_strength_1.0/highway_7_10v_0.25p_constrained.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `fullsweep/sweep_strength/sweep_strength_1.0/highway_7_10v_0.25p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `gbt-tcn-v1.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `latex_papers/paper_conf_12pg.tex` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `latex_papers/paper_conf_8pg.tex` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `latex_papers/paper_journal_20pg.tex` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `latex_papers/refs.bib` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_001/analysis.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/compose.config.yml` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_001/compose.ps.txt` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_001/dashboard.pip.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/dashboard.state.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `livedashboard/wsl_4v1a_001/dmesg.oom.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/docker.info.txt` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_001/docker.version.txt` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_001/env.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/host.cpu.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/host.disk.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/host.mem.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/host.uname.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/image_created.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/images.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/oom.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/README.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/run1.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `livedashboard/wsl_4v1a_001/stats.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_001/wsl_4v1a_001.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `livedashboard/wsl_4v1a_frozen/analysis.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/compose.config.yml` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/compose.ps.txt` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/container_env.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/dashboard.pip.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/dashboard.state.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/dmesg.oom.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/docker.info.txt` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/docker.version.txt` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/env.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/host.cpu.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/host.disk.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/host.mem.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/host.uname.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/image_created.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/images.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/oom.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/README.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/stats.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_frozen/wsl_4v1a_frozen.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `livedashboard/wsl_4v1a_frozen/wsl_4v1a_frozen.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `livedashboard/wsl_4v1a_nocontinual/analysis.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/compose.config.yml` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/compose.ps.txt` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/dashboard.pip.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/dashboard.state.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/dmesg.oom.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/docker.info.txt` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/docker.version.txt` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/env.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/host.cpu.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/host.disk.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/host.mem.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/host.uname.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/image_created.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/images.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/oom.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/README.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/stats.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/timestamp_probe.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `livedashboard/wsl_4v1a_nocontinual/wsl_4v1a_nocontinual.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `livedashboard/wsl_4v1a_nocontinual/wsl_4v1a_nocontinual.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `LLD_Template.docx` | User-supplied Word template; preserved and used as the formatting source | Document source | Read; not overwritten |
| `majorityByzantine/majority_byzantine_corrupt.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `majorityByzantine/majority_byzantine_failsafe.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `newcryptorun/console_output_newcryptorun.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `newcryptorun/crypto_benchmark.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `newcryptorun/crypto_benchmark.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `Paper_Generation_Prompt.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/.dockerignore` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `project/.env` | Environment file identified; secret values intentionally not reproduced | 2 | Names/content withheld for secret safety |
| `project/.env.example` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/attacker/__init__.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.4 | Documented |
| `project/attacker/attacker.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.4 | Documented |
| `project/attacker/Dockerfile` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `project/attacker/entrypoint.sh` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `project/attacker/fl_poisoning.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.4 | Documented |
| `project/attacker/generator.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.4 | Documented |
| `project/attacker/requirements.txt` | Declared Python dependency constraints | 2 | Inventory coverage |
| `project/benchmark/analyse_sweep.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/anchor_criterion.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/attribute_false_positives.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/automotive_platforms.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/benchmark_crypto.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/benchmark_ids.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/blacklist_grid.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/collapse_results.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/collect_run.sh` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `project/benchmark/constrained_sim.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/dashboard.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/detector_conformance.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/detector_rule_compare.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/detector_sigma_sweep.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/diagnose_stage2_threads.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/dt_reference.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/live/__init__.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/live/app.js` | Live dashboard UI source, screens and HTTP endpoints | 3.8 | Feature surface documented; file indexed |
| `project/benchmark/live/bsm_sub.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/live/keys/ecdh_network_private.pem` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/benchmark/live/keys/ecdh_network_public.pem` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/benchmark/live/keys/kyber1024_network_private.bin` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/benchmark/live/keys/kyber1024_network_public.bin` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/benchmark/live/keys/kyber_network_private.bin` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/benchmark/live/keys/kyber_network_public.bin` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/benchmark/live/map.js` | Live dashboard UI source, screens and HTTP endpoints | 3.8 | Feature surface documented; file indexed |
| `project/benchmark/live/map_probe.js` | Live dashboard UI source, screens and HTTP endpoints | 3.8 | Feature surface documented; file indexed |
| `project/benchmark/live/page.html` | Live dashboard UI source, screens and HTTP endpoints | 3.8 | Feature surface documented; file indexed |
| `project/benchmark/live/road.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/live/serve.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/live/server.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/live/state.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/live/style.css` | Live dashboard UI source, screens and HTTP endpoints | 3.8 | Feature surface documented; file indexed |
| `project/benchmark/live/tail.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/live/vendor/echarts.min.js` | Live dashboard UI source, screens and HTTP endpoints | 3.8 | Feature surface documented; file indexed |
| `project/benchmark/live/vendor/VENDOR.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/live_capture.sh` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/benchmark/make_figures.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/make_report.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/make_tables.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/METRICS_FOR_PAPER.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/benchmark/naming_drift.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/our_offline_results.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/paper3_reference.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/paper_reference.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/preflight_sweep.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/project_record.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/README.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/benchmark/RELATED_WORK_FOR_PAPER.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/benchmark/requirements.txt` | Declared Python dependency constraints | 2 | Inventory coverage |
| `project/benchmark/results/collected/t70/preflight.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/benchmark/results/collected/t70/RUN_INFO.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/benchmark/results/collected/t71/preflight.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/benchmark/results/collected/t71/RUN_INFO.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/benchmark/results/constrained_sim.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/results/crypto_benchmark.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/results/crypto_benchmark.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/benchmark/results/dark/fig10_confusion_matrix.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig11_catch_scenario_spread.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig12_fltp_protocol.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig13_crypto_escalation.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig14_hardware_feasibility.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig15_dt_skew.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig16_thread_study.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig17_krum_separation.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig18_sybil_gate.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig19_architecture.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig1_kem.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig20_pipeline.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig21_threat_model.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig22_krum_geometry.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig23_output_ceiling.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig24_no_threshold.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig25_anchor_recovery.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig26_detector_rules.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig27_zscore_ceiling.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig28_frozen_control.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig29_log_ordering.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig2_signatures.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig3_threshold_operating_point.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig4_fp_attribution.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig5_f1_vs_support.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig6_catch_per_class.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig7_strength_curve.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig8_penetration_grid.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dark/fig9_error_budget.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/dt_reference.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/results/fig10_confusion_matrix.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig11_catch_scenario_spread.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig12_fltp_protocol.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig13_crypto_escalation.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig13_crypto_escalation.tif` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig14_hardware_feasibility.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig15_dt_skew.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig16_thread_study.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig17_krum_separation.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig17_krum_separation.tif` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig18_sybil_gate.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig19_architecture.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig19_architecture.tif` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig1_kem.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig20_pipeline.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig20_pipeline.tif` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig21_threat_model.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig22_krum_geometry.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig23_output_ceiling.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig24_no_threshold.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig25_anchor_recovery.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig26_detector_rules.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig27_zscore_ceiling.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig28_frozen_control.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig29_log_ordering.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig2_signatures.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig3_threshold_operating_point.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig4_fp_attribution.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig5_f1_vs_support.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig5_f1_vs_support.tif` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig6_catch_per_class.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig6_catch_per_class.tif` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig7_strength_curve.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig8_penetration_grid.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig8_penetration_grid.tif` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/fig9_error_budget.png` | Rendered figure or visual artifact; mapped to benchmark/design context | 3.8, 4.2 | Inventory only; not reproduced except generated LLD diagrams |
| `project/benchmark/results/ids_benchmark.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/results/live/fmt.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/live/fmt2.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/live/oc2.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/live/phase52_anchor.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/live/phase52_floor.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/live/road_highway_7_Test.json` | Test source/fixture documentation and conformance scope | 3.9 | Inventory coverage |
| `project/benchmark/results/live/t60.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/live/t70.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/live/t71.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/live/t72.live.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/live/t72.stop` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/live/td.stop` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/live/td2.stop` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/live/td3.stop` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/benchmark/results/range_rate_validation.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/results/run2_analysis.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/results/runs/thr995_10veh.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/results/runs/thr995_4veh_noFL.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/results/runs/threshold_analysis_10veh.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/results/runs/threshold_analysis_4veh.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/results/superseded/console_output_newcryptorun.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/benchmark/results/superseded/crypto_benchmark_5iter_unknownhost.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/results/superseded/crypto_benchmark_60iter_unknownhost.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/benchmark/results/TABLES.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/benchmark/results/target_model.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/benchmark/run_anchor_validation.sh` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/benchmark/run_detector_validation.sh` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/benchmark/run_penetration_sweep.sh` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/benchmark/run_with_dashboard.sh` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/benchmark/signoff/a1_archives.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/signoff/a2_numbers.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/signoff/a3_implementation.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/signoff/a4_claims.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/signoff/a5_repro.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/signoff/a6_docs.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/signoff/a7_ops.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/signoff_audit.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/sweep_results.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/target_model.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/threshold_analysis.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/benchmark/validate_range_rate.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.8 | Documented |
| `project/build_notebook.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.10 | Documented |
| `project/BUILD_PLAN.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/CLAUDE.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/common/__init__.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/common/channel_model.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/common/class_taxonomy.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/common/constants.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/common/cpu_budget.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/common/cpu_budget.sh` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/common/feature_engineering_online.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/common/fl_crypto.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/common/generate_network_keys.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/common/message_schema.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/common/model_tcn.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/common/network_keys/ecdh_network_private.pem` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/common/network_keys/ecdh_network_public.pem` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/common/network_keys/fl_ecdh_network_private.pem` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/common/network_keys/fl_ecdh_network_public.pem` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/common/network_keys/fl_kyber_network_private.bin` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/common/network_keys/fl_kyber_network_public.bin` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/common/network_keys/kyber1024_network_private.bin` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/common/network_keys/kyber1024_network_public.bin` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/common/network_keys/kyber_network_private.bin` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/common/network_keys/kyber_network_public.bin` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/common/redis_channels.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/common/replay_source.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/common/runtime_config.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.2 | Documented |
| `project/DASHBOARD_SPEC.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/docker-compose.nxp_s32g3.yml` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `project/docker-compose.unconstrained.yml` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `project/docker-compose.yml` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `project/Dockerfile` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `project/doctor.sh` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/Federated_Learning-based_Misbehavior_Classification_System_for_VANET_Intrusion_Detection.pdf` | Supporting presentation/document artifact; indexed, content not reproduced unless cited | 4.2 / Appendix B | Inventory only |
| `project/FINDINGS.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/FIX_PACKAGE_H75.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/fl_base_paper.pdf` | Supporting presentation/document artifact; indexed, content not reproduced unless cited | 4.2 / Appendix B | Inventory only |
| `project/fl_server/__init__.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.5 | Documented |
| `project/fl_server/aggregation_metrics.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.5 | Documented |
| `project/fl_server/attack_detector.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.5 | Documented |
| `project/fl_server/Dockerfile` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `project/fl_server/fedprox.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.5 | Documented |
| `project/fl_server/krum.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.5 | Documented |
| `project/fl_server/requirements.txt` | Declared Python dependency constraints | 2 | Inventory coverage |
| `project/fl_server/server.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.5 | Documented |
| `project/gbt-tcn.log` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/gbt-tcn_v0.ipynb` | Notebook metadata/cells; code-defined classes and callables indexed | 3.6 / 3.10.1 | Documented |
| `project/gbt-tcn_v1.ipynb` | Notebook metadata/cells; code-defined classes and callables indexed | 3.6 / 3.10.1 | Documented |
| `project/ids_gbt_tcn/artifacts/README.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/ids_gbt_tcn/export_anchor_set.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.6 | Documented |
| `project/ids_gbt_tcn/feature_engineering.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.6 | Documented |
| `project/ids_gbt_tcn/model_tcn.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.6 | Documented |
| `project/ids_gbt_tcn/windowing.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.6 | Documented |
| `project/ids_training_gbt_tcn.ipynb` | Notebook metadata/cells; code-defined classes and callables indexed | 3.6 / 3.10.1 | Documented |
| `project/idsbasepaper.pdf` | Supporting presentation/document artifact; indexed, content not reproduced unless cited | 4.2 / Appendix B | Inventory only |
| `project/model/combined_pipeline_metrics_highway_2_highway_7_urban_2_urban_7_Test.json` | Test source/fixture documentation and conformance scope | 3.9 | Inventory coverage |
| `project/model/stage1_feature_cols_highway_2_highway_7_urban_2_urban_7.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/model/stage1_gbt_highway_2_highway_7_urban_2_urban_7.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/model/stage1_metrics_highway_2_highway_7_urban_2_urban_7.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/model/stage2_anchor_highway_2_highway_7_urban_2_urban_7.npz` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/model/stage2_classes_highway_2_highway_7_urban_2_urban_7.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `project/model/stage2_scaler_highway_2_highway_7_urban_2_urban_7.npz` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/model/stage2_tcn_highway_2_highway_7_urban_2_urban_7.pt` | Binary/media/archive artifact; identified by inventory but not reproduced | 4.2 / Appendix B | Inventory only |
| `project/PAPER.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/PAPER_OUTLINE.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/pqcbasepaper.pdf` | Supporting presentation/document artifact; indexed, content not reproduced unless cited | 4.2 / Appendix B | Inventory only |
| `project/preflight.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.10 | Documented |
| `project/preflight_reproduce.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.10 | Documented |
| `project/range_rate_run.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/range_rate_run2.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/range_rate_run3.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/REPORT.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/reports/coord_collapse_off.html` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/reports/coord_collapse_on.html` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/reports/full_sweep.html` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/reports/majority_byzantine_corrupt.html` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/reports/sweep_20v_025p.html` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/reports/sybil_multi_identity.html` | Configuration or repository support artifact | 2, 3.10–3.11 | Inventory coverage |
| `project/requirements.txt` | Declared Python dependency constraints | 2 | Inventory coverage |
| `project/run.sh` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `project/RUNNING.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/smoke_postfix.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `project/stop.sh` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `project/tests/run_suite.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase10_feature_parity.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase11_fl_pytorch.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase12_docker_run_fixes.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase13_beacon_binding.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase13_bsm_cadence.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase14_concurrency_rotation.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase15_per_message_crypto.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase16_identity_eviction.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase17_hardening.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase18_fl_dynamic.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase19_fl_round_loop.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase1_fixes.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase20_krum_round_quality.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase21_attacker_campaigns.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase22_family_logging.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase23_sweep_scaling.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase24_stage1_only.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase25_below_floor_backoff.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase26_attack_mode_parsing.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase27_blacklist_accumulation.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase28_timing_probe.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase29_trajectory_session.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase30_fl_inference_isolation.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase31_channel_and_perf.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase32_rx_profile.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase33_cpu_budget.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase34_replay_trace_length.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase35_runtime_config.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase36_poison_strength.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase37_container_env.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase38_coordinated_poisoning.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase39_multi_identity_sybil.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase40_dashboard.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase41_benchmark_wiring.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase42_paper_transcription.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase43_alert_identity.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase44_training_conformance.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase45_krum_single_pass_and_lru.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase46_doc_currency.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase47_host_env.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase48_live_dashboard.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase49_nano_timestamps.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase50_rehearsal_anchor.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase51_detector_rule.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase52_runner_scripts.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase53_ops_scripts.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase6_constants.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase7_fl_lifecycle.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase8_pqc_crypto.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/tests/test_phase8b_crypto_refinements.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.9 | Documented |
| `project/V2V_FL_IDS_Requirements-270726.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/vehicle/attack_logger.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.3 | Documented |
| `project/vehicle/client.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.3 | Documented |
| `project/vehicle/continual_trainer.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.3 | Documented |
| `project/vehicle/crypto_switch.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.3 | Documented |
| `project/vehicle/entrypoint.sh` | Build, deployment, automation or operational configuration | 2, 3.10–3.11 | Inventory coverage |
| `project/vehicle/generator.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.3 | Documented |
| `project/vehicle/ids_inference.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.3 | Documented |
| `project/vehicle/network_controller.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.3 | Documented |
| `project/vehicle/replay_buffer.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.3 | Documented |
| `project/vehicle/requirements.txt` | Declared Python dependency constraints | 2 | Inventory coverage |
| `project/vehicle/rx_profile.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.3 | Documented |
| `project/vehicle/timing_probe.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.3 | Documented |
| `project/vehicle/vehicle.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.3 | Documented |
| `project/veremi_nextgen/dataset_download_links.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/veremi_nextgen/download_veremi_nextgen.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.7 | Documented |
| `project/veremi_nextgen/extract_veremi_nextgen.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.7 | Documented |
| `project/veremi_nextgen/flatten_and_label.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.7 | Documented |
| `project/veremi_nextgen/requirements.txt` | Declared Python dependency constraints | 2 | Inventory coverage |
| `project/veremi_nextgen/RUN_ON_REMOTE_MACHINE.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `project/veremi_nextgen/run_pipeline.py` | Source declarations, signatures, member assignments and callable implementation excerpts | 3.7 | Documented |
| `project_beforeclean_140826.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_d1.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_d2.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_d3.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_d4.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_d5.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_d6.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_d7.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_f1.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_f2.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_f3.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_f4.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_lewisthegoat.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_lundu.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_max.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_senna.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_t1.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_t2.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_t3.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_t4.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_t5.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_t6.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_t7.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v10.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v11.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v12.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v13.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v14.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v15.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v2.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v3.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v4.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v5.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v6.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v7.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v8.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `project_v9.rar` | Archived historical experiment/source snapshot; member paths indexed, payload not exhaustively reviewed | 4.2 | Historical archive; not exhaustively read |
| `README.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `Report_format.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `SETUP.md` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `sweep_10vehicles/console output.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `sweep_10vehicles/highway_7_10v_0.25p_constrained.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `sweep_10vehicles/highway_7_10v_0.25p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `sweep_10vehicles/highway_7_10v_0.50p_constrained.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `sweep_10vehicles/highway_7_10v_0.50p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `sweep_10vehicles/highway_7_10v_0.75p_constrained.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `sweep_10vehicles/highway_7_10v_0.75p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `sweep_20vehicles/console output.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `sweep_20vehicles/highway_7_20v_0.25p_constrained.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `sweep_20vehicles/highway_7_20v_0.25p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `sweep_20vehicles/highway_7_20v_0.50p_constrained.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `sweep_20vehicles/highway_7_20v_0.50p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `sweep_20vehicles/highway_7_20v_0.75p_constrained.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `sweep_20vehicles/highway_7_20v_0.75p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `sweep_rund/console output.txt` | Project guidance, design evidence, result log or report; cited where relevant | 1–4, Appendices B and D | Inventory coverage |
| `sweep_rund/highway_7_10v_0.25p_constrained.log.txt` | Runtime, training, build, or experiment log; mapped to results/evidence | 3.8, 4.2 | Experiment artifact indexed; only cited records summarized |
| `sweep_rund/highway_7_10v_0.25p_constrained.meta.json` | Model, benchmark, report or configuration artifact; cited by result scope | 2, 3.8, 4.2 | Inventory coverage |
| `VeMisNet.pdf` | Supporting presentation/document artifact; indexed, content not reproduced unless cited | 4.2 / Appendix B | Inventory only |
| `VeReMi_NextGen_A_Dataset_for_Evaluating_Misbehavior_Detection_Systems_in_VANETs.pdf` | Supporting presentation/document artifact; indexed, content not reproduced unless cited | 4.2 / Appendix B | Inventory only |
| `website pdf.pdf` | Supporting presentation/document artifact; indexed, content not reproduced unless cited | 4.2 / Appendix B | Inventory only |

## Explicit exclusions and limitations

- Build/cache directories and binary dataset partitions are excluded as requested. `project/dataset/flat` is not present in this workspace.
- `.env` was inventoried but its values were not read into the deliverable to avoid exposing secrets. `.env.example` and runtime configuration are documented as configuration sources.
- The 37 RAR bundles were identified as historical project snapshots and their member paths were indexed with tar; their duplicate/historical source and logs were not exhaustively extracted and read. `Final_run.zip` member names were inspected but its payloads were not exhaustively read. The active source of truth is the current `project/` tree.
- All Python source files were parsed and definitions indexed; the DOCX carries exact source excerpts for class methods and module-level/nested callables. Dynamic dispatch and behavior in dependencies are not inferred.
- The historical requirements specification is superseded. Appendix D therefore maps derived current requirements, not every stale requirement statement as if it were current.
- Not applicable/not found: no current HLD/SRS identified; no live dashboard container; no production database; no real vehicle radio deployment; no automotive-hardware validation; no project timeline for further exploration.

## Feature checklist

| Implemented feature / surface | LLD location |
|---|---|
| Dataset acquisition, extraction, flattening, labeling and recorded-message replay | 3.2, 3.3, 3.7, 4.1 |
| Streaming and batch feature engineering; V1 schema and model artifact parity | 3.2, 3.3, 3.6, 3.9, 4.1 |
| LightGBM Stage 1 and PyTorch TCN Stage 2, plus relational Sybil path | 3.2, 3.3, 3.6, 4.1–4.2 |
| Redis BSM / crypto signaling; message schema, taxonomy, runtime configuration | 3.2, 3.3, 3.11 |
| Vehicle detection, family/exact logging, accumulation gate, blacklist and local crypto escalation | 3.3, 4.1–4.2 |
| Hybrid classical/PQC operations, key material generation and rotation | 3.2–3.3, 4.2 |
| Flower Stage-2 federation, Krum, duplicate collapse, FedProx and attack detector | 3.3–3.5, 4.1–4.2 |
| Attacker campaigns, replay and poisoning controls | 3.4, 3.5, 4.1–4.2 |
| Offline comparison, sweep analysis, crypto benchmarking, figures, reports, static/live dashboards | 3.8, 4.2 |
| Preflight, run/capture/stop scripts, notebook assembly, reproducibility tools | 3.10, 3.11 |
| Test suite and phase-by-phase regression/conformance surfaces | 3.9 |
| Docker deployment, model/data mounts, Redis and service ports | 2, 3.11 |

## Verification

The generated DOCX was reopened with python-docx and its ZIP package passed integrity checking. It contains 30 embedded diagram PNGs and retains the template's header image; the example media is absent. The document has an updateable Word TOC field with cached section labels; right-click it in Word and choose **Update Field** to refresh page numbers and heading links.

- All 1,245 Python and notebook callable definitions were checked against their generated LLD sections.
- Ten representative source signatures and implementation lines were spot-checked against the source.
- Template placeholder phrases and yellow-highlighted runs: zero remaining.
- Diagram source/render pairs: 30 Mermaid files and 30 high-resolution PNGs.
- No unit suite was run because the changes are documentation deliverables only.
