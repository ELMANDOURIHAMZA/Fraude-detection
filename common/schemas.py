"""Dataset and transaction contracts.

PaySim column names below are the expected public PaySim schema. They must still be
checked against the actual CSV header before a data run is considered validated.
This module has no Spark or Pydantic runtime dependency.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping
from uuid import NAMESPACE_URL, uuid5


PAYSIM_TARGET = "isFraud"
CREDITCARD_TARGET = "Class"

PAYSIM_EXPECTED_COLUMNS = (
    "step",
    "type",
    "amount",
    "nameOrig",
    "oldbalanceOrg",
    "newbalanceOrig",
    "nameDest",
    "oldbalanceDest",
    "newbalanceDest",
    "isFraud",
    "isFlaggedFraud",
)

CREDITCARD_EXPECTED_COLUMNS = (
    "Time",
    *(f"V{i}" for i in range(1, 29)),
    "Amount",
    "Class",
)

# These fields are retained in the raw event for audit/reconciliation but must not
# be passed to the online model as predictors.
PAYSIM_FORBIDDEN_MODEL_FEATURES = frozenset(
    {"newbalanceOrig", "newbalanceDest", "isFlaggedFraud", PAYSIM_TARGET}
)

PAYSIM_SPARK_DDL = """
step BIGINT,
type STRING,
amount DOUBLE,
nameOrig STRING,
oldbalanceOrg DOUBLE,
newbalanceOrig DOUBLE,
nameDest STRING,
oldbalanceDest DOUBLE,
newbalanceDest DOUBLE,
isFraud INT,
isFlaggedFraud INT
""".strip()

VALID_PAYSIM_TYPES = frozenset(
    {"PAYMENT", "TRANSFER", "CASH_OUT", "DEBIT", "CASH_IN"}
)


class TransactionValidationError(ValueError):
    """Raised when a raw PaySim transaction violates the data contract."""


@dataclass(frozen=True, slots=True)
class TransactionEvent:
    """Versioned envelope around one original PaySim row."""

    event_id: str
    source: str
    schema_version: str
    ingested_at: str
    row_index: int
    payload: Mapping[str, Any]


def validate_header(
    actual_columns: list[str] | tuple[str, ...],
    expected_columns: tuple[str, ...],
    *,
    dataset_name: str,
    allow_extra: bool = False,
) -> None:
    """Validate required columns while preserving the actual source ordering."""
    actual = tuple(column.strip() for column in actual_columns)
    missing = sorted(set(expected_columns) - set(actual))
    extra = sorted(set(actual) - set(expected_columns))
    if missing or (extra and not allow_extra):
        details = []
        if missing:
            details.append(f"missing columns: {missing}")
        if extra and not allow_extra:
            details.append(f"unexpected columns: {extra}")
        raise ValueError(f"{dataset_name} schema mismatch ({'; '.join(details)})")


def validate_model_feature_columns(columns: list[str] | tuple[str, ...]) -> None:
    """Reject target or post-transaction/leakage fields in a model feature list."""
    forbidden = sorted(set(columns) & PAYSIM_FORBIDDEN_MODEL_FEATURES)
    if forbidden:
        raise ValueError(
            "Forbidden PaySim model feature(s): "
            + ", ".join(forbidden)
        )


def paysim_model_feature_columns(
    source_columns: list[str] | tuple[str, ...],
) -> list[str]:
    """Return source columns eligible for review as features, excluding leakage fields."""
    excluded = PAYSIM_FORBIDDEN_MODEL_FEATURES
    return [column for column in source_columns if column not in excluded]


def _as_finite_float(value: Any, field: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise TransactionValidationError(
            f"{field} must be numeric; received {value!r}"
        ) from exc
    if not math.isfinite(parsed):
        raise TransactionValidationError(f"{field} must be finite")
    return parsed


def validate_paysim_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalize one raw PaySim record without dropping raw fields."""
    missing = sorted(set(PAYSIM_EXPECTED_COLUMNS) - set(record))
    if missing:
        raise TransactionValidationError(f"Missing required fields: {missing}")

    normalized = dict(record)
    try:
        step = int(record["step"])
    except (TypeError, ValueError) as exc:
        raise TransactionValidationError("step must be an integer") from exc
    if step < 0:
        raise TransactionValidationError("step cannot be negative")

    transaction_type = str(record["type"]).strip().upper()
    if transaction_type not in VALID_PAYSIM_TYPES:
        raise TransactionValidationError(
            f"Unsupported PaySim transaction type: {transaction_type!r}"
        )

    amount = _as_finite_float(record["amount"], "amount")
    if amount < 0:
        raise TransactionValidationError("amount cannot be negative")

    for field in ("oldbalanceOrg", "newbalanceOrig", "oldbalanceDest", "newbalanceDest"):
        value = _as_finite_float(record[field], field)
        normalized[field] = value

    def parse_binary(field: str) -> int:
        value = int(record[field])
        if value not in (0, 1):
            raise TransactionValidationError(f"{field} must be 0 or 1")
        return value

    normalized.update(
        {
            "step": step,
            "type": transaction_type,
            "amount": amount,
            "nameOrig": str(record["nameOrig"]),
            "nameDest": str(record["nameDest"]),
            "isFraud": parse_binary("isFraud"),
            "isFlaggedFraud": parse_binary("isFlaggedFraud"),
        }
    )
    return normalized


def make_paysim_event(
    record: Mapping[str, Any],
    *,
    row_index: int,
    ingested_at: datetime | None = None,
) -> TransactionEvent:
    """Build a deterministic event envelope for a source row."""
    if row_index < 0:
        raise ValueError("row_index must be non-negative")
    payload = validate_paysim_record(record)
    identity = f"paysim:{row_index}:{payload.get('step')}:{payload.get('nameOrig')}"
    event_id = str(uuid5(NAMESPACE_URL, identity))
    timestamp = ingested_at or datetime.now(timezone.utc)
    return TransactionEvent(
        event_id=event_id,
        source="paysim",
        schema_version="1.0",
        ingested_at=timestamp.astimezone(timezone.utc).isoformat(),
        row_index=row_index,
        payload=payload,
    )
