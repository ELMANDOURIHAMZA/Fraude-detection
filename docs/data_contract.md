# Data contract

## Scope

This contract defines the expected source format and the event envelope used by the
independent ingestion/ML contribution. It intentionally keeps the PaySim and Credit
Card Fraud datasets separate.

**Verification status:** the GitHub tree currently exposes Git LFS pointer files for
both CSVs. Their recorded LFS object sizes are 493,534,783 bytes (PaySim) and
150,828,752 bytes (Credit Card Fraud). The actual CSV headers and row-level values
have not yet been read in this execution environment. The column lists below are
therefore expected schema definitions and must be confirmed by running the audit
against the downloaded LFS objects before any experiment is reported as validated.

## 1. PaySim source dataset

Path: `data/raw/PS_20174392719_1491204439457_log.csv`

Expected target: `isFraud`.

Expected columns:

| Column | Expected type | Meaning / usage |
|---|---|---|
| step | integer | Simulation time step |
| type | string | Transaction type |
| amount | numeric | Transaction amount |
| nameOrig | string | Origin account identifier |
| oldbalanceOrg | numeric | Origin balance before transaction |
| newbalanceOrig | numeric | Origin balance after transaction; excluded from model features |
| nameDest | string | Destination account identifier |
| oldbalanceDest | numeric | Destination balance before transaction |
| newbalanceDest | numeric | Destination balance after transaction; excluded from model features |
| isFraud | binary | Ground-truth target; never a model feature |
| isFlaggedFraud | binary | Rule-derived indicator; excluded from model features |

The implementation must validate the actual CSV header. Unexpected or missing columns
must be reported, not silently renamed or discarded.

### Raw event versus model features

The raw event may retain all validated source columns for audit and reconciliation.
The model feature builder must separately exclude:

- `isFraud` (target leakage);
- `isFlaggedFraud` (rule-derived signal);
- `newbalanceOrig` (post-transaction field);
- `newbalanceDest` (post-transaction field).

The inclusion of pre-transaction balance fields, identifiers, and transaction type
must be justified separately by the online feature-availability and privacy review.

## 2. Credit Card Fraud source dataset

Path: `data/raw/creditcard.csv`

Expected target: `Class`.

Expected feature columns: `Time`, `V1` through `V28`, and `Amount`.

This dataset is a separate offline benchmark. Its columns must not be combined with
PaySim columns or fed into the PaySim streaming schema.

The audit must confirm the real header, row count, target values, missingness, and
class distribution before training.

## 3. Event envelope

A normalized event contains:

| Field | Type | Requirement |
|---|---|---|
| event_id | string | Deterministic unique identifier for a source row |
| source | string | Dataset/source identifier (for example, `paysim`) |
| schema_version | string | Version of the event contract |
| ingested_at | ISO-8601 string | UTC ingestion timestamp |
| row_index | integer | Zero-based source row index |
| payload | object | Original validated source fields |

The event envelope is additive: it must not mutate or discard the original row.

## 4. Validation rules

For the expected PaySim schema:

- required columns must be present;
- `step` must be a non-negative integer;
- `type` must be a supported transaction type;
- `amount` and balance fields must be finite numeric values;
- `amount` must be non-negative;
- `isFraud` and `isFlaggedFraud` must be binary;
- source identifiers must be preserved as strings.

Invalid events must be rejected with a machine-readable reason. Raw records must not
be silently coerced into a different transaction.

## 5. Temporal and evaluation contract

- PaySim chronological ordering is based on `step`, subject to confirmation from
  the actual data.
- Credit Card chronological ordering is based on `Time`, subject to confirmation.
- Training, validation, and replay/test partitions must be chronological and disjoint.
- Threshold selection happens on validation only.
- The threshold is frozen before the final replay/test evaluation.
- Resampling (including SMOTE) is applied to training only.

## 6. Compatibility

The Python contract module has no mandatory Spark dependency. It exposes a Spark DDL
string for downstream integration. Spark jobs can consume the same field definitions
without making Spark necessary for unit tests.
