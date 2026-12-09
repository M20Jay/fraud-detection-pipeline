# Real-Time Credit Card Fraud Detection

A fraud-scoring service that reads card transactions from a stream, scores each one in real time, stores every prediction, and reports its own health on a live dashboard. It covers the whole path: data, model, API, streaming, monitoring, deployment, and an evaluation that is honest about uncertainty.

**Live API:** [interactive docs](https://martin-mlops.com/fraud/docs)

**Model card:** [MODEL_CARD.md](MODEL_CARD.md)

**Stack:** Python · scikit-learn · XGBoost · FastAPI · PostgreSQL · Redis · Kafka · Prometheus · Grafana · Docker · MLflow

## Highlights

- **Fast.** 22 ms average response time against a target of under 200 ms. Every prediction is logged and explainable.
- **Evaluated honestly.** Out-of-fold PR-AUC of 0.846 on 394 frauds, checked across four time blocks with bootstrap confidence intervals instead of a single split.
- **Operated, not just trained.** Streaming pipeline, caching, metrics, and a five-panel Grafana dashboard.
- **A written retrain rule.** Defined and back-tested before it was needed, so retraining is not decided by noise.
- **Built with attacks in mind.** Evasion, data poisoning and model extraction are treated as design inputs.

## The problem

A model that is 99.8% accurate can be useless. The data is the public Kaggle Credit Card Fraud Detection set (28 anonymised PCA features, plus Amount and Time). Only 492 of its 284,807 transactions (0.17%) are fraud, so a model that predicts "not fraud" every time scores 99.83% accuracy and catches nothing. The main metric is therefore **PR-AUC**, which cannot be fooled by that imbalance. Candidate models are compared by cross-validated PR-AUC (see Evaluation).

Fraud is also adversarial. An attacker does not need to beat the model, only to map its decision boundary by probing near the threshold and then walk around it. That attack class is called **evasion**, and this project designs against it.

| Threat | Mitigation |
|---|---|
| **Data poisoning:** manipulated labels slowly shift what the model treats as normal | Human-reviewed retraining. A challenger must beat the current model before it is promoted |
| **Model extraction:** many queries used to reverse-engineer the model | The API returns `risk_level` and top contributing factors, not raw probabilities or feature weights |
| **Evasion:** probing near the decision boundary | Decision logic stays server-side and every prediction is logged for review |

In production this service is stage one of a five-stage response pipeline: **Detection → SIEM → Case management → SOAR → Feedback**. The analyst's final call flows back as a label that closes the loop into the next retrain.

![Five-stage detection to response pipeline](screenshots/day8_5stage_handoff.png)

## Architecture

```
creditcard.csv (284,807 transactions)
      ↓
fraud_raw table (PostgreSQL)
      ↓
Scaler + classifier pipeline, compared by cross-validated PR-AUC
      ↓
fraud_pipeline.pkl
      ↓
FastAPI scores transactions in real time
      ↓
Redis caches predictions (300 s TTL)
      ↓
Kafka producer → Kafka consumer (streaming)
      ↓
fraud_predictions table (PostgreSQL)
      ↓
Prometheus scrapes /metrics every 15 s
      ↓
Grafana: 5-panel live monitoring dashboard
```

| Service | Port | Purpose |
|---------|------|---------|
| PostgreSQL | 5433 | Raw data and all predictions |
| Redis | 6379 | Prediction cache (300 s TTL) |
| Kafka | 9092 | Streaming pipeline |
| Zookeeper | 2181 | Kafka coordination |
| Prometheus | 9090 | Scrapes FastAPI metrics every 15 s |
| Grafana | 3000 | Live dashboard |

**FastAPI scoring live:**

![FastAPI live scoring](screenshots/day4_fastapi.png)

**Kafka producer streaming from PostgreSQL, and consumer scoring in real time:**

![Kafka producer](screenshots/day4_producer.png)
![Kafka consumer](screenshots/day4_consumer.png)

**Grafana monitoring dashboard:**

![Grafana dashboard](screenshots/day5_grafana.png)

## Evaluation: is the score honest?

A single score on a single split can hide a lot. The evaluation in `notebooks/03_Rigour_Pass.ipynb` asks whether the score is trustworthy and whether it holds up over time.

**Method**

- **Out-of-fold scores.** Every training transaction is scored by a model that never saw it.
- **PR-AUC** (average precision) is the main metric. A model with no skill scores about the fraud rate, roughly 0.0017.
- **Stability over time.** The training rows are cut into four time blocks of equal width. Row counts differ because some periods are busier.
- **Uncertainty.** Each block's PR-AUC gets a 95% bootstrap interval (500 resamples). Frauds and non-frauds are resampled separately, so each resample keeps the block's fraud count.

**Model comparison** (5-fold stratified cross-validation on the training split; PR-AUC, mean ± standard deviation; a selection of the configurations compared)

| Model | PR-AUC |
|---|---|
| XGBoost (scale_pos_weight) | 0.849 ± 0.018 |
| Random Forest | 0.834 ± 0.027 |
| Random Forest (class_weight) | 0.834 ± 0.018 |
| XGBoost | 0.833 ± 0.026 |
| LightGBM | 0.767 ± 0.027 |
| Logistic Regression (class_weight) | 0.757 ± 0.052 |
| Logistic Regression | 0.747 ± 0.049 |

XGBoost with class weighting scored highest, and its out-of-fold scores are the ones evaluated below. The top four are within about one standard deviation of each other, so this is a small edge, not a clear win. LightGBM scored lower in this comparison and is not among the candidates. Class imbalance is handled with class weights: ADASYN was tested against them in the same cross-validation and gave no reliable gain, so it was dropped. Scaling happens inside the pipeline, so each fold learns its scaling only from its own training part.

**Results (training split, out-of-fold, XGBoost with class weights)**

| Block | Rows | Frauds | Fraud rate | PR-AUC | 95% interval | ROC-AUC |
|-------|------|--------|-----------|--------|--------------|---------|
| 0 | 37,904 | 111 | 0.0029 | 0.948 | 0.909 – 0.977 | 0.998 |
| 1 | 77,768 | 105 | 0.0014 | 0.793 | 0.723 – 0.861 | 0.956 |
| 2 | 37,959 | 81 | 0.0021 | 0.858 | 0.785 – 0.927 | 0.996 |
| 3 | 74,214 | 97 | 0.0013 | 0.786 | 0.701 – 0.860 | 0.978 |
| All | 227,845 | 394 | 0.0017 | 0.846 | | |

**What this shows**

- Block 0 is clearly higher than blocks 1 and 3: its interval does not overlap theirs. It is not clearly higher than block 2.
- Blocks 1, 2 and 3 cannot be told apart. With 81 to 111 frauds per block, the intervals are wide and overlap.
- PR-AUC rises with the fraud rate, and block 0 has about twice the rate of blocks 1 and 3. ROC-AUC does not depend on the rate and is high in every block (0.956 to 0.998), so ranking quality is good throughout.

**Sealed test set**

20% of the rows were set aside before any modelling and were not used to choose models, settings or the threshold. The final XGBoost pipeline was fitted once on all training rows. The test set was then scored once, at a decision threshold (0.14) chosen beforehand on out-of-fold scores.

| Measure | Result |
|---|---|
| PR-AUC | 0.879 (95% bootstrap range 0.816 to 0.936) |
| Random-guess PR-AUC | 0.0017 |
| Cost saved vs flagging nothing | 40,054 (95% range 22,322 to 63,167) |
| Cost saved vs threshold 0.5 | 809 |

The test set has 56,962 transactions and about 98 frauds, so the ranges are wide. The result is consistent with cross-validation (0.849 ± 0.018). The cost figures rest on assumed costs, not measurements: a missed fraud costs the transaction amount x 4.61 (LexisNexis Risk Solutions, 2025, US and Canada merchants) and a false alarm costs 3.47 (Signifyd, manual review). They show the size of the effect, not a forecast for any one bank. Moving from 0.5 to 0.14 gains little here. The live API still flags at 0.5.

**Calibration.** Raw out-of-fold scores were already close to honest (Brier 0.000443, against about 0.0017 for no skill). Isotonic and Platt scaling improved the Brier score only slightly and lowered PR-AUC, so the raw scores are used.

**Retrain rule**

Retrain when the upper 95% bound of PR-AUC is below 0.80 in two evaluated windows in a row. A window is only evaluated if it has at least 100 confirmed frauds. Using the upper bound means the rule fires on strong evidence, not on a lucky or unlucky sample. Back-tested on these blocks it never fires; blocks 2 and 3 have 81 and 97 frauds, so they are skipped as too small to judge. The 0.80 floor is a proposed policy, not a derived value. In production, labels arrive late, and input drift checks run separately.

The reusable code is in `src/rigour.py` and is covered by tests.

## What the live API serves

The deployed API currently serves the Random Forest pipeline saved in April, before the evaluation above. The evaluated XGBoost pipeline has not been deployed yet.

## Demo run

The pipeline flagged 50 of 200 streamed transactions, with a combined value of $4,504.47 (average $85.11). This is a demo sample from the stream, not a performance measure: its 25% flag rate is far above the real fraud rate of 0.17%. Model quality is assessed in the evaluation above.

## Run it

```bash
# 1. Start the Docker services
docker compose up -d

# 2. Start the API (terminal 1)
uvicorn src.app:app --reload --port 8000

# 3. Stream transactions and score them (terminals 2 and 3)
python src/kafka_producer.py
python src/kafka_consumer.py

# Evaluation: run notebooks/03_Rigour_Pass.ipynb from inside the notebooks/ folder
python -m pytest tests -q                              # tests for src/rigour.py
mlflow ui --backend-store-uri sqlite:///mlflow.db      # view the logged evaluation run
```

If a local PostgreSQL clashes with port 5433, stop the local one before starting Docker. The data file `data/creditcard.csv` is not committed; see `data/README.md`.

## Repository layout

```
data/            # creditcard.csv (not committed)
grafana/         # Prometheus scrape config
notebooks/       # 01 EDA and features · 02 preprocessing and modelling · 03 evaluation rigour pass
sql/             # table definitions
src/
  app.py                 # FastAPI + Redis + PostgreSQL
  kafka_producer.py      # streams transactions to Kafka
  kafka_consumer.py      # consumes and scores transactions
  load_raw_data.py       # loads creditcard.csv into PostgreSQL
  features.py            # single source of truth for the model's input columns (training and API share it)
  modeling.py            # model pipelines: scaling inside the pipeline, class-weighted candidates
  train.py               # loads the data and seals a test set
  compare.py             # compares candidate models by cross-validated PR-AUC
  rigour.py              # time blocks, per-block PR-AUC with intervals, retrain rule
tests/           # tests for src/rigour.py
docker-compose.yml · render.yaml · requirements.txt
```

## Limits and next steps

- One public dataset with anonymised features, and about 100 frauds per block. In a live system the windows would be weeks long, and thresholds would be set with the business.
- Labels in fraud arrive late, so performance monitoring lags; input drift is monitored separately.
- Next: serve the evaluated XGBoost pipeline, saved with the pinned scikit-learn version, in place of the April model.
- Next: a CI workflow that runs the tests on every pull request.

---

Part of a portfolio of 12 production ML systems: [github.com/M20Jay](https://github.com/M20Jay)
