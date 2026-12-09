# Model card: credit card fraud scoring

**Version:** 1.0 · **Date:** 9 December 2026 · **Owner:** Martin James Ng'ang'a · **Code:** [fraud-detection-pipeline](https://github.com/M20Jay/fraud-detection-pipeline)

This card describes two models, because they are not the same. The **served model** is what the live API runs today. The **evaluated model** is what the rigour-pass evaluation measured. Moving the service to the evaluated model is planned and not yet done.

## Purpose and intended use

Scores card transactions for the likelihood of fraud, as the first stage before human review. The API returns a risk level and the main contributing factors for each transaction, and every prediction is stored.

**Intended users:** fraud analysts and engineers building a review workflow.

## Out of scope

- Blocking customers or declining payments automatically, without human review.
- Other datasets, banks, card networks, countries or time periods. The input features are anonymised components of one public dataset, so the model cannot be applied to different data without retraining.
- Use as a performance benchmark based on the demo run. The demo's 25% flag rate is far above the real fraud rate of 0.17%.

## Models

| | Served model | Evaluated model |
|---|---|---|
| Algorithm | Random Forest with default settings | XGBoost with class weights (`scale_pos_weight`) |
| Pipeline | StandardScaler + classifier | Scaler inside the pipeline + classifier |
| Class imbalance | ADASYN resampling of the training set | Class weights; ADASYN was tested and dropped |
| Saved | April 2026 | Not saved for serving yet |

## Data

Public Kaggle Credit Card Fraud Detection dataset: 284,807 transactions, 492 frauds (0.17%). The features are 28 anonymised PCA components (V1 to V28), plus Amount and Time. The training split holds 227,845 rows and 394 frauds. A test set was sealed and not used to choose models.

## Evaluation

**Served model.** At build time Random Forest was chosen from four candidates on PR-AUC, scoring 0.8684 (project notes). That evaluation predates the rigour pass and used a different protocol (a single held-out split), so it is not comparable with the figures below.

**Evaluated model** (cross-validated, training split, out-of-fold):

- 5-fold stratified cross-validation, PR-AUC, mean ± standard deviation: XGBoost with class weights 0.849 ± 0.018; Random Forest 0.834 ± 0.027; Random Forest with class weights 0.834 ± 0.018; XGBoost 0.833 ± 0.026; LightGBM 0.767 ± 0.027; Logistic Regression with class weights 0.757 ± 0.052. The top four are within about one standard deviation of each other.
- Pooled out-of-fold PR-AUC for the evaluated model: 0.846 (394 frauds). A model with no skill would score about 0.0017.
- Stability over four equal time blocks, with 95% bootstrap intervals:

| Block | Frauds | PR-AUC | 95% interval |
|---|---|---|---|
| 0 | 111 | 0.948 | 0.909 – 0.977 |
| 1 | 105 | 0.793 | 0.723 – 0.861 |
| 2 | 81 | 0.858 | 0.785 – 0.927 |
| 3 | 97 | 0.786 | 0.701 – 0.860 |

Block 0 is clearly higher than blocks 1 and 3. Blocks 1, 2 and 3 cannot be told apart. ROC-AUC is between 0.956 and 0.998 in every block.

## Decision bands

The API sets two things from the predicted fraud probability. The **fraud flag** is true when the probability is above 0.5. The **risk level** is HIGH at 0.7 or above, MEDIUM from 0.3 to 0.7, and LOW below 0.3. The two are independent: a MEDIUM transaction below 0.5 is not flagged as fraud. Both are fixed values in the API code.

## Limits and known issues

- One public dataset, anonymised features, and about 100 frauds per time block, so block-to-block differences are mostly within noise.
- The served model has not been retrained since April and is not the model that was evaluated.
- The served model file was saved with scikit-learn 1.8.0, while the project pins 1.4.2. Loading it prints a version-mismatch warning.
- The 22 ms average response time in the live deployment comes mainly from the Redis cache (project notes: model inference alone is about 50 ms, a cache hit about 1 ms).
- Fraud labels arrive late in real systems, so performance monitoring on live data lags.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Evasion: probing near the decision boundary | Decision logic stays server-side; every prediction is logged for review |
| Data poisoning: manipulated labels shift what counts as normal | Human-reviewed retraining; a challenger must beat the current model before promotion |
| Model extraction: many queries used to copy the model | The API returns a risk level and top factors, not raw probabilities or feature weights |

## Monitoring and retraining

Prometheus scrapes the API's metrics every 15 seconds, and a five-panel Grafana dashboard shows requests, value at risk, transactions scored, risk levels and recent predictions. Retrain when the upper 95% bound of PR-AUC is below 0.80 in two evaluated windows in a row, where a window needs at least 100 confirmed frauds. The 0.80 floor is a proposed policy. The rule is implemented in `src/rigour.py` and tested.

## Sealed test set and calibration (evaluated XGBoost model)

**Sealed test set.** 20% of the rows were set aside before any modelling: 56,962 transactions, about 98 frauds, fraud rate 0.00172. The final pipeline was fitted once on all of train. The test set was scored once, at a threshold frozen beforehand.

| Measure | Result |
|---|---|
| PR-AUC | 0.879 (95% bootstrap range 0.816 to 0.936) |
| Random-guess PR-AUC | 0.0017 |
| Cost at threshold 0.14 | 9,019 |
| Cost at threshold 0.5 | 9,828 |
| Cost if nothing is flagged | 49,073 |
| Saved vs flagging nothing | 40,054 (95% range 22,322 to 63,167) |
| Saved vs threshold 0.5 | 809 |

This is consistent with the cross-validation result on train (0.849 ± 0.018). The test set has few frauds, so the ranges are wide. The money figures rest on assumptions, not measurements: a missed fraud costs amount x 4.61 (LexisNexis Risk Solutions, True Cost of Fraud Study 2025, US/Canada merchants) and a false alarm costs 3.47 (Signifyd, manual review). They show the size of the effect, not a forecast for any one bank. The threshold 0.14 was chosen on out-of-fold training scores and stayed between 0.07 and 0.14 in 11 of 12 alternative cost assumptions. The live API still flags at 0.5.

**Calibration.** Checked on out-of-fold training scores, not on the sealed test set. Raw scores were already close to honest: Brier 0.000443, against about 0.0017 for no skill. Isotonic (0.000419) and Platt (0.000414) improved it only slightly and lowered PR-AUC in the fold-wise comparison (0.846 to 0.831 and 0.836), so the evaluated model uses raw scores.

## Not assessed

- Fairness across customer groups: the dataset has no demographic attributes, so it cannot be assessed here.
- Behaviour on real production traffic, or over months (the data covers about two days).

## Updates

Update this card whenever the served model changes, and re-run the evaluation when it does.
