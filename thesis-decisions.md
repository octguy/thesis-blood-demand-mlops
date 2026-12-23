# Thesis Decisions

Recorded on 2026-12-08. These are design decisions and settings to test for the thesis. The evaluation will establish how well they work.

## 1. Thesis scope and demonstration

- **Working title:** Research and Application of DevOps and MLOps for Managing the AI Model Lifecycle, with a Demonstration Application.
- **Research question:** Can an MLOps workflow respond to changing demand and use observed forecasts to decide when to keep or automatically replace the active model? The thesis covers ingestion, validation, preprocessing, training, validation and testing, and model evolution after deployment.
- **Demonstration:** Use observed public Zenodo data to produce next-day platelet forecasts with a lower, middle, and upper estimate. Design the input format so a hospital data adapter can run the same workflow and produce ranges per blood product in the units recorded by the source.
- **Tool shortlist:** GitOps, Argo CD, and Kubernetes for delivery and operation, MLflow for model tracking and versioning, Prometheus and Grafana for observability, and Streamlit for the forecast and evaluation views.

## 2. Automatic replacement and forecast display

Start candidate searches **on a schedule and after repeated misses above the upper estimate**, even if the Population Stability Index (PSI) stays steady. Searches run in the background while the active model continues to serve forecasts. PSI can flag a shift in the distribution of demand. Daily forecasts and their matched actuals show how well the model performed.

The candidate runs alongside the active model. A paired scored day qualifies when both models issued a forecast and the actual demand is available. Collect comparisons on paired days before an automatic decision.

### Promotion criteria under investigation

Automatic promotion is the intended behavior. The evidence required to promote is still open.

- **Comparison length and minimum improvement — open.** The earlier proposal used at least **14 paired scored days** and any reduction in average pinball loss. Investigate how much evidence a two-week window provides and what improvement would justify a switch. Compare longer windows and assess a minimum improvement on the development data.
- **Worst upper miss — open.** The earlier proposal allowed a candidate’s worst upper miss to exceed the active model’s by up to **10% of that miss and one unit**. Investigate sensitivity to a single unusual day and whether the one-unit buffer has a comparable meaning across products. An upper miss is the number of units by which actual demand exceeds the upper estimate, with zero for days within that bound. In the proposal, a five-unit worst miss sets a candidate limit of $5 + 0.10 \times 5 + 1 = 6.5$ units.

- **Daily planning view:** Show one forecast range from the active model and the date it was issued. Staff decide how to use the range.
- **Model evaluation view:** Show both ranges, the actual when available, the daily scores, and the reason the system kept or replaced the active model.

## 3. How to test the lifecycle

Replay three policies from the same starting model on the same dates. Each forecast and model decision uses only information available at the time.

| Policy | Scheduled searches | Searches after repeated upper misses |
|---|---|---|
| Fixed | No | No |
| Schedule-only | Yes | No |
| Adaptive | Yes | Yes |

Use the same candidate and promotion rules in the two update policies. Compare schedule-only with fixed to measure the effect of scheduled updates. Compare adaptive with schedule-only to measure the added value of reacting to repeated misses. The proposed Zenodo chronology uses **2016–2017 for initial fitting**, **2018 for designing and testing the rules**, and **2019 for the final replay**. Freeze the rules before the final replay.

Report average pinball loss, coverage, average range width, and upper misses on matched dates. Keep daily actuals and each model’s bounds so a large miss or a day that drives the average can be examined. Record searches and model changes to explain how the results were achieved.

**Better sooner — measurement open.** The goal is to measure when users receive better forecasts after a real change in demand. The earlier proposal counted the days from the start of a change to the end of the first full seven-day stretch in which adaptive beat schedule-only on those same days. Investigate whether a week of lower relative loss captures a meaningful improvement. Compare that measure with time to reach a shared acceptable score and with the number and size of large upper misses after the change. Use the forecasts actually shown to users. Use search and promotion dates to explain the timing, and report the full replay alongside the change periods.

### MLOps reaction to data changes

**Research question:** When both models make next-day platelet forecasts using the same newly available data, how does daily versus weekly refitting affect how quickly forecasts adapt to sustained demand changes and how strongly they react to temporary spikes?

Compare both schedules on the same dates with the same model family and training-window length. Check forecast errors after isolated spikes and after sustained changes, alongside the overall average.

## 4. How to mark a change in observed demand

Use **observed Zenodo demand** to identify change periods. One unusual week that returns to normal is a spike. Two unusual weeks on opposite sides of normal are also two unusual weeks. A sustained change requires two consecutive weeks in the same direction.

1. For a possible change, use the **eight completed weeks before it** to establish a reference. Find the median weekly total and the median of the absolute distances from that median. The second number measures how far a weekly total typically falls from the reference.
2. Hold that reference fixed for the next two weeks. Mark a sustained change when both weekly totals are on the **same side** of the reference median and each is at least **three times** the typical distance away. The starting cutoff of three aims to reduce sensitivity to ordinary noise.
3. Date the change to the **first** of the two weeks. The second week confirms it in hindsight. Use the change date for analysis. During the replay, the adaptive policy starts searches using the scheduled and observed-performance rules above.

## 5. Settings to settle on the development data

- **Search schedule and upper-miss trigger:** Choose the schedule. For the repeated-miss trigger, compare starting a search at **4 versus 6 upper misses in the last 28 scored days**. Count the extra searches and whether they lead to candidates worth using. Both thresholds are candidates for testing.
- **Promotion score:** Decide whether the primary pinball average includes the middle estimate alongside the two bounds.
- **Missing Friday:** Zenodo is missing **March 1, 2019**. The options discussed were the average of the six observed days in that week for a retrospective weekly total, or the median of the previous four observed Fridays for a same-weekday estimate using prior data. The fill rule is still open. Mark any estimate and exclude that date from forecast scoring. If the fill determines whether a week qualifies as a sustained change, check the result with the incomplete week omitted.
