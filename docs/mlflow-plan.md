# MLflow development and reproducibility plan

**Implementation authorized.** The owner approved D1–D19, D20 and D21 (22 December 2026) and directed GPT-6.2 Sol (medium) to implement with independent review. Each real experiment batch needs separate approval, including pilot and reproduction runs. Bring any new decisions to the owner.

## Approved decisions

- D1 — Independently retrain from raw inputs through evaluation using MLflow alone.
- D2 — Preserve historical records and rerun every distinct study from scratch.
- D3 — Cover exploration, features, selection, backtests, policies, gates and operational training.
- D4 — Capture genuine attempts, failures and timestamps without inventing history.
- D5 — Obtain owner approval for decisions and batches before acting.
- D6 — Organize each experiment around one engineering question.
- D7 — Use native MLflow tables and charts with a fresh-browser acceptance test.
- D8 — Log fitted candidates in Models and register qualified deployable versions with lineage and decision history.
- D9 — Compare only runs with matching data, target and evaluation protocols.
- D10 — Adopt option B. Trace training, evaluation, promotion and sampled inference. Exclude sensitive hospital data.

- D11 — Accept named Views with a Charts click and direct chart links. Verify ordinary navigation separately. MLflow 3.18 opens a table by default.
- D12 — Use names like zenodo-2018-platelet-total-model-comparison. Pilot the nine candidates and prerequisites. Separate targets and evaluation types. Reserve 2019 for final evaluation after the protocol is frozen.
- D13 — Rank quantile forecasts by mean pinball loss. Show MAE, RMSE, coverage against 80% and width. Preserve historical selection rules. Register deployable candidates that pass validation and applicable gates. Require existing shadow criteria for promotion.
- D14 — Use an isolated MLflow workspace for reruns. Start with public Zenodo data. Keep private work in an authorized private MLflow store and flag unavailable sources. Leave live aliases unchanged.
- D15 — Store source, data and an offline runnable environment in MLflow. Require identical inputs, splits and decisions. Use absolute and relative tolerances of 1e-8 for predictions and metrics on the same platform. The exact formula of each check is in [tai-lap.md](tai-lap.md); numbers recomputed without retraining use 1e-9. Review exceptions individually.
- D16 — Trace every training, evaluation and promotion workflow with fold summaries. Sample 5% of inference requests. Allow only sanitized metadata, timings, IDs and outcomes. Retain study traces with the study and inference traces for 30 days in the new store. Measure overhead before rollout.
- D17 — Recover historical protocols from version history first. Submit reconstructions for approval and label them separately. Defer new tuning and expanded experiments.
- D18 — Move the entire ML summary into native MLflow. Use Experiments, saved Views, charts, Models, the registry and Traces. Retire the Streamlit research page, CSV tables and engineering diagnostics. Preserve historical reports as evidence.
- D19 — Keep Streamlit read-only for operations users. Isolate optional presenter actions to the authenticated development demo. Production must work with no demo data, credentials, routes or controls enabled.
- D20 — 2026-12-22, owner. Two separate MLflow instances: `mlflow` is Production and stores only Production runs (training, gates, challenger daily scores, promotions, traces); `mlflow-dev` is the engineer's workbench (studies, Dev, notebooks). Only code and configuration are promoted, through a git commit and the image built from it. Production trains its own models from that release, and its own gate and shadow choose between them. No model, run or registry entry crosses. Each Production training, gate and challenger run records the full git commit of the release, whether it was clean, the configuration hash and the data hash, and `tools/verify_production.py` checks them. The workbench records each candidate's full specification (`candidate_spec`) only so an engineer can copy it into a committed configuration file; nothing in Production reads the workbench. The study tools refuse a store that already holds the Production experiment or model.
- D21 — 2026-12-22, owner. Operations monitoring is in Grafana, by forecast date, reading the operations store read-only. The Streamlit page shows only the forecast. This replaces the part of D19 that gave operations users a Streamlit view; the rest of D19 stands. The limits Grafana draws come from flat, stable keys in `state.policy`: `psi_warning`, `psi_critical`, `psi_window_days`, `psi_reference_days`, `window_days` (display copies; decisions read the configuration).

**Demo presentation requirement.** Put a floating time controller over the actual Dev or Prod operations page. Use the same renderer, layout, chart styles, labels and widgets at every date. The overlay is the only visual difference. Keep simulation state local to the viewing session. Play, pause, seek and return to the latest data in place. Hide future observations and alerts. Production simulation must never write to the underlying environment. Verify equal views at a matching date with the overlay hidden, including narrow screens.

## Ownership and migration checks

| Surface | Acceptance check |
|---|---|
| MLflow | From a fresh session, find experiment inventory and evidence coverage, rank models, compare policies, and inspect candidate features, performance, shadow results, promotion history and training evidence. Verify filters exclude failed or unrelated runs. Distinguish an artifact manifest from a verified reproduction. |
| Streamlit | Verify forecasts, intervals, planning, actuals and operational alerts remain usable without MLflow or research CSVs. Check the former research URL, navigation and public controls. Confirm public visits cannot write state. |
| Optional demo | Check disabled, unauthorized and authorized access. Verify smooth in-place time changes, no standalone replay page, no visual differences outside the overlay, and no production mutations. Only authenticated presenters may change Dev state. The base deployment needs no demo overlay. |
| Rollout | Validate with isolated synthetic fixtures first. Obtain approval before changing existing MLflow metadata, rerunning real studies or switching live services. Verify the MLflow destination before retiring the deployed research page. |

## Later approvals requiring evidence

- Approve the reconciled inventory, exact names, comparison groups, source snapshots, exclusions and any reconstructed protocols. Include deleted studies referenced by configuration, such as the calibration grid.
- Approve each batch after reviewing run count, compute and storage estimates, dependencies and impact. Review deviations, failed reproductions and proposed changes to thresholds or sampling before proceeding.
- Approve final holdout use, release and any live registry or alias changes separately. No historical deletion is proposed.

## Implementation sequence and acceptance checks

1. **Reconcile the history.** Map notebooks, scripts, reports, local tracking stores and the 589 visible runs to original attempts. Distinguish live tracking, later publication, missing evidence and duplicates. Policy trials already use local MLflow before publication. Deliver a ledger mapping each distinct study to a fresh execution, including source IDs and dependencies. Preserve the originals.
2. **Agree on comparisons.** Pilot the nine 2018 total platelet candidates. Require the same target, units, data snapshot, dates, horizon, folds and metric definitions. Separate point, quantile and interval evaluations by target and keep pipeline summaries out of rankings. Approve experiment names, ranking criteria and any exclusions before implementation.
3. **Verify native views.** The original project saved column layouts only. Installed MLflow 3.18 distinguishes shared views from ordinary navigation. Test named saved views and direct chart links separately. From a fresh browser, enter through MLflow → Experiments → Runs. Check that model, feature set, pinball loss, MAE, 80% coverage and interval width are visible and comparable. Test native ranking and coverage versus width charts in a second clean session. Verify both the named View with one Charts click and the direct chart link.
4. **Capture attempts as they happen.** Start tracking before work in notebooks, selection, backtests, gate evaluations, policy trials and operational training. Log dataset inputs, parameters, seeds, fold metrics, predictions and outcomes. Verify a failed fit, interrupted attempt and retry remain distinguishable. Block untracked experiment execution.
5. **Verify tracing.** Link traces to runs and model versions. Inspect training, fold evaluation, promotion and sampled inference spans in MLflow. Check for sensitive payloads and measure latency and storage impact. Verify tracing failures cannot hide failed runs or interrupt serving.
6. **Make models discoverable.** Link fitted candidates to their runs and evaluation data in Logged Models. Apply D13 to deployable candidates. Verify version descriptions, signatures, lineage, decision evidence and alias history. Keep live aliases and serving behavior unchanged during evaluation.
7. **Prove independent reproduction.** Package approved source data, code, environment, configuration, splits and a runnable entry point in MLflow. Keep private data in its authorized store. From a clean environment without a checkout or local data, retrain using MLflow alone. Track the reproduction and compare predictions, metrics and decisions against owner-approved tolerances.
8. **Rerun from scratch in approved batches.** Submit the pilot and its upstream prerequisites first, then every remaining distinct study in dependency order. Start from approved source snapshots. Recompute features, fits, forecasts, scores and simulated decisions under active MLflow runs. Use prior outputs only for comparison. Isolate historical replay from live serving and label simulated dates separately from actual execution times. For each batch present scope, expected run count, compute cost, storage and impact for approval. Link replacements to historical evidence. Report irrecoverable inputs explicitly. New tuning studies require separate approval.
9. **Verify and hand over.** Reconcile every ledger entry, run focused tracking, artifact, privacy and registry tests, and verify the engineer workflow in a fresh browser. Demonstrate comparison, model discovery, promotion rationale and clean reproduction from the MLflow URL. Report gaps and obtain owner acceptance before any live rollout.
