# Fraud Detection Streaming ML — architecture

## Status and scope

This document describes the intended architecture for the independent ingestion and
ML contribution. It distinguishes implemented interfaces from services that still
require integration and runtime validation.

The repository currently contains a skeleton. The GitHub API exposes the two CSVs as
Git LFS pointers, not as downloadable CSV contents in this execution environment.
No claim is made here that the real datasets have been processed or that Kafka,
Docker, or model training has been executed.

## Dataset responsibilities

- **PaySim** is the primary source for the transaction replay and streaming path.
- **Credit Card Fraud** is an independent offline benchmark.
- The two datasets keep separate schemas, feature pipelines, and evaluation results.

## Intended flow

```text
PaySim CSV (real rows)
       |
       v
Producer / replay
       |
       v
Redpanda topic: transactions.raw
       |
       +---- invalid/test messages ---> transactions.dlq
       |
       v
Bronze (immutable raw events)
       |
       v
Quality checks / Silver transformations
       |
       v
Online feature preparation
       |
       v
Versioned fraud model
       |
       +---- predictions / scores ---> Gold output
       |
       +---- high-risk events -------> fraud.alerts

Credit Card Fraud CSV
       |
       v
Independent offline EDA and benchmark ML
```

## Component responsibilities

| Component | Responsibility |
|---|---|
| `common/config.py` | Shared environment-backed configuration |
| `common/schemas.py` | Raw transaction validation and event contract |
| `scripts/prepare_data.py` | Chunked data checks and deterministic preparation |
| `producer/replay.py` | Reproducible PaySim event replay |
| `scripts/init_topics.ps1` | Idempotent Redpanda topic initialization |
| `scripts/load_test.py` | Broker acknowledgement throughput and latency measurements |
| `ml/src/` | Offline features, imbalance strategies, training, and evaluation |
| `ml/notebooks/01_eda.ipynb` | Real-data exploratory analysis |
| `tests/unit/` | Isolated deterministic unit tests |

The Bronze/Silver/Gold processing jobs and downstream services owned by other team
members are integration points, not assumed to be implemented by this contribution.

## Streaming and data integrity

- Raw events preserve the original validated payload.
- Data-quality failures are routed to a DLQ by the consumer/streaming integration.
- Invalid load-test messages must be explicitly marked as test traffic.
- The default replay preserves the original PaySim target distribution and labels.
- Fraud-rate manipulation is permitted only for controlled load/test scenarios and
  must never alter the ground-truth target or final ML evaluation data.

## ML and leakage controls

PaySim and Credit Card Fraud are trained and evaluated separately.

For PaySim, the expected post-transaction and rule-derived fields
(`newbalanceOrig`, `newbalanceDest`, `isFlaggedFraud`) and the target
(`isFraud`) are excluded from model predictors. Their raw values may still be kept
for audit. All remaining feature candidates require a review of online availability,
privacy, and leakage risk.

For each model:

1. fit on chronological `train`;
2. select the decision threshold on `val`;
3. freeze the threshold;
4. evaluate once on chronological `replay`/holdout.

Resampling is applied to training only.

## Runtime topology

The full topology is intended to use Redpanda and Redpanda Console. The lightweight
Compose topology is intended to run only the Redpanda broker with constrained local
resources. Docker image versions, ports, persistence, and health checks must be
validated against the selected compatible releases before deployment.

## Validation status

The following are not yet verified in this execution environment:

- Downloading the Git LFS object contents;
- Real-data row counts, headers, and class distributions;
- Docker Compose startup;
- Redpanda topic creation and message publication;
- Model training on the original full datasets;
- End-to-end streaming and latency.

These checks must be performed before the corresponding components are described
as operational.
