# MLflow study inventory

> **Lưu trữ.** Hồ sơ của các lần chạy cũ, không còn đúng với hệ thống hiện tại và không được cập nhật nữa.

## Reproduction status

The public 2018 studies below were each run once and then repeated in a separate MLflow store on 21 December 2026. Dates, inputs, predictions and metrics matched at absolute and relative tolerances of `1e-8`. The stores and their full record stay on the project server, outside this repository.

| Study | Original run | Reproduction run |
|---|---|---|
| Nine-model pilot | `4591e571b89b428dbb4831265343f9b0` | `4834e79711164b4dbbea0c278585eed9` |
| Rolling-origin backtest | `7495d9ea2ba0436b9b5bf60b54075d95` | `02b46423b3b8490da3051d4e483981e0` |
| Predictor selection, 479 fits | `5d854d03e09a44d5915bb39cb65286c4` | `e15e929b51f84f82a14de0702f088fab` |

The four update policies were also reproduced. The schedule, calibration, threshold and decision-hindsight scripts were restored from `8f983a4` on 22 December 2026 and rerun on data up to 31 December 2018; the results are in [nghien-cuu.md](../nghien-cuu.md). The restored runs read no 2019 data. The original decision-hindsight run did (January and February 2019, for the decision of 10 November 2018). Scripts that read 2019 and notebooks that mix in private sources were excluded.

## Study inventory

The pilot uses total platelet demand from public Zenodo record 14651033. The training snapshot contains 1,096 original source rows ending on 31 December 2018. The 2019 holdout stays outside the pilot bundle. This inventory maps code, reports and current tracking evidence to proposed batches.

| Order | Original evidence | Proposed scope and prerequisites |
|---|---|---|
| 1 | `reports/zenodo_selection.csv`, `configs/public/zenodo_candidates.yaml`, `notebooks/_selection_study.py` | Fixed nine-candidate public pilot. Rebuild the source dates and feature tables from the development snapshot, then evaluate seven model families and two benchmarks on the same 365 dates, with Q10/Q50/Q90, a one-day horizon, and refits every 30 days. Compare in `zenodo-2018-platelet-total-model-comparison`. |
| 2 | `notebooks/eda.ipynb`, `notebooks/motamedi_eda.ipynb`, `8f983a4:notebooks/{01_eda_malaysia_donations,05_eda_zenodo,06_eda_zenodo_sau,07_eda_malaysia_co_so,08_eda_ghana}.py` | Inventory descriptive questions and recover each original source snapshot. Keep Zenodo, Malaysia, Ghana and hospital results in separate experiments. Check whether deleted scripts duplicate the surviving notebooks before any batch. Private sources require a separate owner-approved destination and authorization. |
| 3 | `notebooks/predictor_screening.ipynb`, `notebooks/predictor_selection.ipynb`, `notebooks/freeze_predictors.py`, `reports/zenodo_{shortlists,conditional,enrichment}.csv` | Rebuild features, solo screening, combinations, holiday sensitivity, backward verification, conditional enrichment and shortlist scoring from a clean source. Preserve published thresholds and split by target and engineering question. The historical report import recorded successful fits after work; the tracked CLI now records fit attempts before work. |
| 4 | `7e180dd:notebooks/{lasso_predictor_selection,automated_selection_cycle}.ipynb`, historical group-first benchmarks in `notebooks/_study_sources.py` | Recover prior selection protocols by revision and compare with Batch 3. Reuse genuine identical evidence and submit differences or missing prerequisites for approval. |
| 5 | `configs/public/zenodo_daily.yaml`, `src/bloodcast/pipeline.py`, `8f983a4:notebooks/02_plot_backtest.py` | Recover the backtest protocol and source versions. Separate point, quantile and interval experiments by series. Keep pipeline summaries outside rankings. Require separate approval before opening the 2019 holdout. |
| 6 | `configs/public/ops_zenodo_dev2018.yaml`, `src/bloodcast/ops/compare.py`, `reports/zenodo_policy_comparison.csv`, `8f983a4:notebooks/{06_retrain_schedule,07_calibration,08_alert_thresholds,09_threshold_variants,10_decision_hindsight}.py` | Reconstruct schedules, calibration, thresholds and decision comparisons from the recovered revisions and their required replay inputs. The calibration grid specifies 25 settings plus the original comparison methods. Approve the recovered protocol before executing it. Recompute policy trials with an isolated registry. |
| 7 | `src/bloodcast/ops/daily.py`, `tools/init_demo_env.py`, published gate, version and operational training experiments | Replay public development gates, training and shadow decisions after the policies are frozen. Preserve the old registry, aliases and records. Capture the event date separately from the actual tracking timestamp. |
| 8 | `configs/public/ops_zenodo_daily.yaml` and existing reports that describe testing in 2019 | Final holdout verification after the owner approves the frozen protocol and access to the holdout. |

Git retains the deleted study scripts at `8f983a4`, before removal by `d329509`. The older selection notebooks are available at `7e180dd`, before removal by `4350a73`. The local artifact tree has five numbered directories and 444 `MLmodel` files.

The read-only server inventory identified 589 unique current run IDs. All 479 selection-study rows share study ID `6878c6027dcc84f85300c07813d94447`. The 74 backtest rows comprise two parent runs and 72 children with reciprocal `replicated_by` links. The first parent is `d2a7e6f1475d46a7aec867ae5dffcee6` and the confirmation is `0b9d44769d1341698e78e18eca527057`. Nine gates resolve to initial runs. Twenty policy or version `source_run_id` values do not resolve on this server. Seven operational runs carry `isolated_replay_run` tags. Recovering missing original attempts, checksums and inputs remains a separate historical verification task.

## Pilot protocol

The pilot schedules one protocol run, nine candidate runs, 13 rolling origins per candidate and nine Logged Models for final-fold inspection. The 117 rolling fits can each call multiple estimators internally. Registration requires the applicable validation and gate. Promotion remains governed by shadow evidence.

Approve the exact public source checksum, the tracked code revision, the destination and the wheelhouse for the target platform before execution. The locally checked wheelhouse is approximately 268 MiB. Artifact volume above that depends on fitted folds. Collect wall time, artifact bytes and trace overhead in the approved pilot before estimating the historical batches. Independent reproduction is a separate batch with the same fit count and a separate destination. It should have no repository checkout and obtain the bundle and reference evidence through MLflow.

## Operator procedure

The pilot accepts an offline wheelhouse and an output directory that does not exist. The wheelhouse is checked against `requirements.lock.txt` before fitting. With the approved source and dependencies prepared, run the command from a clean checkout.

```bash
.venv/bin/python notebooks/track_model_pilot.py \
  --wheelhouse /path/to/approved-wheels \
  --workspace /path/to/new-pilot-workspace
```

The workspace contains `mlflow.db` and `artifacts`. In an isolated MLflow server, point the backend at that database. In MLflow, select **Model training** and open the pilot experiment. **Runs → Views → Pilot comparison** loads the shared table. Select **Chart view** for the pinball ranking and coverage-versus-width plot. A link that includes `viewStateShareKey=bloodcast-pilot&workflowType=machine_learning&compareRunsMode=CHART` opens the chart directly.

In the shared study store, **Views → Chính sách** on `zenodo-2018-policies` and **Views → Chọn mô hình** on `zenodo-2018-selection` open the ranked historical comparisons. Use the experiment overview for links to the study views and a count of finished runs and artifact manifests as of publication. Open the run artifacts and Models for the evidence. A manifest records packaged evidence. A verified replay has a separate reproduction run.

Preview native views for existing experiments with `.venv/bin/python tools/track_zenodo.py --tracking-uri TRACKING_URI --views`. Add `--apply-views` only after the owner approves a metadata refresh for that store. The refresh updates experiment metadata and leaves runs, artifacts, and aliases intact. Use `--mlflow-url BROWSER_URL` when links need an explicit browser base URL.

For reproduction, verify the protocol run's `reproduction_sha256`, extract `reproduction.zip` on the same platform, then follow the bundled `REPRODUCE.md`. The replay checks the original development snapshot, evaluation dates, actuals, fold boundaries and training input digests. It compares predictions and metrics at absolute and relative tolerances of `1e-8` and checks the exact ranking.

Public operational tracing is enabled with `BLOODCAST_TRACE_PUBLIC=1` on the approved isolated deployment. Inference spans are sampled at 5% and sent to a tagged inference experiment. Preview retention with `tools/prune_inference_traces.py --tracking-uri … --experiment …-inference`. Use `--apply` only when authorized to remove traces older than 30 days. Study traces stay with their own experiments. The `trace-retention` Prefect deployment applies the same policy every day. The demo overlay turns the scheduler off, so use the tool there. In an isolated benchmark of 400 calls per arm, 5% sampling added 0.18 ms per call on average.

Notebook fits are recorded without traces in `data/private_reports/.selection_tracking`, under `notebook-predictor-fits` and `exploratory-fits`. Results read from the notebook cache create no run, so fits cached before 22 December 2026 are absent.
