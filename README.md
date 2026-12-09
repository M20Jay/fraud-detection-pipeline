# Week 2 — Real-Time Credit Card Fraud Detection Pipeline

**Author:** Martin James Ng'ang'a | github.com/M20Jay  
**Status:** ✅ Week 2 Complete — Grafana Dashboard Live  
**Stack:** Random Forest · XGBoost · LightGBM · ADASYN · sklearn Pipeline · FastAPI · PostgreSQL · Redis · Kafka · Prometheus · Grafana · Docker

---

## The Problem

A model that's 99.8% accurate can be completely useless — and worse, dangerous.

Fraud detection isn't just a classification problem. It's an adversarial one. Every model has a decision boundary — the exact point where "probably fine" becomes "flag this." An attacker doesn't need to beat the model; they only need to *map* that boundary, through repeated near-threshold probing, and walk around it. This is a real, documented attack class — **evasion attack** — and most fraud-detection writeups never mention it.

This project treats that seriously, from three angles:

### 1. Class imbalance

With 284,807 transactions and only 492 genuinely fraudulent (0.17%), the obvious metric — accuracy — actively lies. A model predicting "not fraud" for everything scores 99.83% while catching nothing.

Four models were trained and compared; the winner was selected by **PR-AUC**, the metric that can't be fooled by this level of imbalance.

### 2. The detection-response gap

A fraud score in isolation is not a decision. In production, this model is stage one of a five-stage pipeline:

`Detection → SIEM → Case Management → SOAR → Feedback`

![Five-stage detection to response pipeline](screenshots/day8_5stage_handoff.png)

The score is correlated against other signals in a **SIEM**, routed to a human analyst through **case management** with the reasoning attached, acted on through **SOAR** tooling (freeze, lock, escalate), and the analyst's final call flows back as a label that closes the loop into the next retrain.

This repo owns stage one, and is explicitly designed to hand off cleanly into the other four.

### 3. Model-level threats, not just data-level ones

| Threat | Mitigation |
|---|---|
| **Data poisoning** — manipulated labels gradually shifting what the model considers "normal" | Human-reviewed retraining — a challenger model must prove it beats the current one before it's ever promoted |
| **Model extraction** — querying the API enough times to reverse-engineer its logic | Returning `risk_level` and top contributing factors, not raw probabilities or full feature weights |

**Target:** under 200ms per transaction. **Achieved:** 22ms average response time, live, with every single prediction logged and explainable.

---

## Live API

🌐 [Interactive Docs](https://martin-mlops.com/fraud/docs)

---

## Architecture

    creditcard.csv (284,807 transactions)
          ↓
    fraud_raw table (PostgreSQL)
          ↓
    ADASYN balancing → 4 Models trained → Random Forest selected (best PR-AUC)
          ↓
    fraud_pipeline.pkl saved
          ↓
    FastAPI (:8002) scores transactions in real time
          ↓
    Redis (:6379) caches predictions (300s TTL)
          ↓
    Kafka producer → Kafka consumer (streaming pipeline)
          ↓
    fraud_predictions table (PostgreSQL) — 200 predictions stored
          ↓
    Prometheus (:9090) scrapes /metrics every 15s
          ↓
    Grafana (:3000) — 5-panel live monitoring dashboard

### In Practice

**FastAPI scoring transactions live:**

![FastAPI live scoring](screenshots/day4_fastapi.png)

**Kafka producer streaming from PostgreSQL:**

![Kafka producer](screenshots/day4_producer.png)

**Kafka consumer scoring in real time:**

![Kafka consumer](screenshots/day4_consumer.png)

**Grafana — 5-panel live monitoring:**

![Grafana dashboard](screenshots/day5_grafana.png)


---

## Project Structure

    fraud-detection-pipeline/
    ├── data/                        # creditcard.csv (gitignored)
    ├── grafana/
    │   └── prometheus.yml           # Prometheus scrape config
    ├── notebooks/
    │   ├── 01_EDA_and_Feature_Engineering.ipynb
    │   ├── 02_Preprocessing_and_Modelling.ipynb
    │   └── 03_Rigour_Pass.ipynb     # out-of-fold evaluation, time stability, retrain rule, MLflow
    ├── notes/
    ├── screenshots/                 # Day screenshots
    ├── sql/                         # Table definitions
    ├── src/
    │   ├── app.py                   # FastAPI + Redis + PostgreSQL
    │   ├── kafka_producer.py        # Streams transactions to Kafka
    │   ├── kafka_consumer.py        # Consumes and scores transactions
    │   ├── load_raw_data.py         # Loads creditcard.csv → PostgreSQL
    │   ├── features.py
    │   ├── modeling.py
    │   ├── train.py
    │   ├── compare.py
    │   ├── rigour.py                # time blocks, per-block PR-AUC with intervals, retrain rule
    │   └── fraud_pipeline.pkl
    ├── tests/
    │   └── test_rigour.py
    ├── .python-version
    ├── docker-compose.yml           # All 6 services
    ├── render.yaml
    ├── requirements.txt
    └── README.md

---

## Services

| Service    | Port | Purpose                              |
|------------|------|--------------------------------------|
| PostgreSQL | 5433 | Stores raw data and all predictions  |
| Redis      | 6379 | Caches predictions (300s TTL)        |
| Kafka      | 9092 | Streaming transaction pipeline       |
| Zookeeper  | 2181 | Kafka coordination                   |
| Prometheus | 9090 | Scrapes FastAPI metrics every 15s    |
| Grafana    | 3000 | Live dashboard — 5 panels            |

---

## How to Run

    # 1. Start all Docker services
    docker compose up -d

    # 2. Kill local postgres if port conflict
    sudo pkill -u martinjames postgres

    # 3. Start FastAPI (Terminal 1)
    uvicorn src.app:app --reload --port 8000

    # 4. Start Kafka producer (Terminal 2)
    python src/kafka_producer.py

    # 5. Start Kafka consumer (Terminal 3)
    python src/kafka_consumer.py

---

## Evaluation Rigour Pass

The original evaluation gave one score on one split. This pass asks harder questions: is the score honest, and does the model hold up over time? The work is in `notebooks/03_Rigour_Pass.ipynb`; the reusable code is in `src/rigour.py`.

**Method**

- **Out-of-fold scores.** Every transaction in the training split is scored by a model that never saw it.
- **PR-AUC** (average precision) is the main metric. A model with no skill scores about the fraud rate, roughly 0.0017 here.
- **Stability over time.** The training rows are cut into four time blocks of equal width. Row counts differ because some periods are busier.
- **Uncertainty.** Each block's PR-AUC gets a 95% bootstrap interval (500 resamples). Frauds and non-frauds are resampled separately, so each resample keeps the block's fraud count.

**Results (training split, out-of-fold)**

| Block | Rows | Frauds | Fraud rate | PR-AUC | 95% interval | ROC-AUC |
|-------|------|--------|-----------|--------|--------------|---------|
| 0 | 37,904 | 111 | 0.0029 | 0.948 | 0.909 – 0.977 | 0.998 |
| 1 | 77,768 | 105 | 0.0014 | 0.793 | 0.723 – 0.861 | 0.956 |
| 2 | 37,959 | 81 | 0.0021 | 0.858 | 0.785 – 0.927 | 0.996 |
| 3 | 74,214 | 97 | 0.0013 | 0.786 | 0.701 – 0.860 | 0.978 |
| All | 227,845 | 394 | 0.0017 | 0.846 | | |

**What this shows**

- Block 0 is clearly higher than blocks 1 and 3: its interval does not overlap theirs. It is not clearly higher than block 2.
- Blocks 1, 2 and 3 cannot be told apart. With only 81 to 111 frauds per block, the intervals are wide and overlap.
- PR-AUC rises with the fraud rate, and block 0 has about twice the rate of blocks 1 and 3. ROC-AUC does not depend on the rate, and it is high in every block (0.956 to 0.998), so the ranking quality is good throughout.

**Retrain rule**

Retrain when the upper 95% bound of PR-AUC is below 0.80 in two evaluated windows in a row. A window is only evaluated if it has at least 100 confirmed frauds. Acting on the upper bound means the rule fires only on strong evidence, not on a lucky or unlucky sample. Back-tested on these blocks it never fires; blocks 2 and 3 have 81 and 97 frauds, so they are skipped as too small to judge. The 0.80 floor is a proposed policy, not a derived value. In production, labels arrive late, and input drift checks run separately.

**Limits**

One dataset, and about 100 frauds per block. In a live system the windows would be weeks, and the thresholds would be set with the business.

**Reproduce**

    pip install -r requirements.txt
    # run notebooks/03_Rigour_Pass.ipynb from inside the notebooks/ folder
    python -m pytest tests -q                              # tests for src/rigour.py
    mlflow ui --backend-store-uri sqlite:///mlflow.db      # view the logged run

The notebook logs one MLflow run (experiment `fraud-rigour-pass`) with the settings, the per-block metrics and the results table. `mlflow.db` is created locally and is gitignored.

---

## Progress

| Day   | Task                                            | Status       |
|-------|-------------------------------------------------|--------------|
| Day 1 | EDA + Feature Engineering                       | ✅ Complete  |
| Day 2 | ADASYN + 4 Models + Random Forest Pipeline saved     | ✅ Complete  |
| Day 3 | FastAPI + Redis caching + Prometheus            | ✅ Complete  |
| Day 4 | Kafka producer + consumer — real time streaming | ✅ Complete  |
| Day 5 | Grafana dashboard — 5 panels live               | ✅ Complete  |
| Day 6 | Business impact analysis                        | ✅ Complete  |
| Day 7 | Deploy to AWS EC2                                | ✅ Complete  |
| Rigour pass | Out-of-fold evaluation, stability over time, retrain rule, MLflow tracking, tests | ✅ Complete |

---

## Day 6 — Business Impact Analysis

> SQL analysis run against 200 live predictions scored by the fraud detection pipeline.

| Metric | Value |
|--------|-------|
| Total Transactions Scored | 200 |
| Fraud Detected | 50 (25%) |
| Legitimate Transactions | 150 (75%) |
| Average Fraud Probability | 23.21% |
| Total Value at Risk (USD) | $4,504.47 |
| Average Fraudulent Amount | $85.11 |

**Key Finding:** The Random Forest model flagged 50 out of 200 transactions as fraudulent,
protecting **$4,504.47** in potential losses. Average fraudulent transaction value was
**$85.11** — consistent with real-world card-present fraud patterns.

---

## Day 5 — Grafana Dashboard

### Full Dashboard — 5 Panels Live

| Panel | Type | Metric |
|-------|------|--------|
| API Requests Per Minute | Time series | rate(http_requests_total[5m]) |
| Total Value at Risk (USD) | Gauge | SUM(value_at_risk) = $4,504 |
| Total Transactions Scored | Stat | COUNT = 200 |
| Risk Level Distribution | Bar gauge | HIGH=17 · MEDIUM=33 · LOW=150 |
| Recent Fraud Predictions | Table | fraud_probability · amount · risk_level |

---

## Day 4 — Kafka Real-Time Streaming

The full architecture is shown in **In Practice**, above.

---

## Dataset

Kaggle Credit Card Fraud Detection — 284,807 transactions — 0.17% fraud rate  
Features: 28 PCA components (V1-V28) + Amount + Time + Class  
Fraud cases: 492 | Legitimate: 284,315

---

*One of 12 production ML systems in my MLOps portfolio. Each runs from a clean clone, with leakage-free evaluation and tests or monitoring.*  
*github.com/M20Jay*
