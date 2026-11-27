#!/usr/bin/env python3
"""Audit exact Git LFS datasets without modifying source files.

Uses only the Python standard library and scans CSV rows incrementally.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

EXPECTED = {
    "paysim": {
        "path": Path("data/raw/PS_20174392719_1491204439457_log.csv"),
        "size_bytes": 493_534_783,
        "sha256": "16910f90577b0d981bf8ff289714510bb89bc71bff7d3f220f024e287e4eea6b",
        "target": "isFraud",
        "expected_columns": [
            "step", "type", "amount", "nameOrig", "oldbalanceOrg",
            "newbalanceOrig", "nameDest", "oldbalanceDest", "newbalanceDest",
            "isFraud", "isFlaggedFraud",
        ],
        "numeric_columns": ["step", "amount", "oldbalanceOrg", "newbalanceOrig",
                            "oldbalanceDest", "newbalanceDest"],
    },
    "creditcard": {
        "path": Path("data/raw/creditcard.csv"),
        "size_bytes": 150_828_752,
        "sha256": "76274b691b16a6c49d3f159c883398e03ccd6d1ee12d9d8ee38f4b4b98551a89",
        "target": "Class",
        "expected_columns": ["Time", *[f"V{i}" for i in range(1, 29)], "Amount", "Class"],
        "numeric_columns": ["Time", "Amount"],
    },
}


def sha256_file(path: Path, chunk_bytes: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(chunk_bytes):
            digest.update(chunk)
    return digest.hexdigest()


def is_lfs_pointer(path: Path) -> bool:
    with path.open("rb") as stream:
        return stream.read(256).startswith(
            b"version https://git-lfs.github.com/spec/v1"
        )


def summarize_numeric(value: str | None, summary: dict[str, Any]) -> None:
    if value is None or value.strip() == "":
        summary["missing"] += 1
        return
    try:
        number = float(value)
    except ValueError:
        summary["invalid_numeric"] += 1
        return
    if not math.isfinite(number):
        summary["non_finite"] += 1
        return
    summary["count"] += 1
    summary["sum"] += number
    summary["min"] = number if summary["min"] is None else min(summary["min"], number)
    summary["max"] = number if summary["max"] is None else max(summary["max"], number)


def scan_csv(path: Path, target: str, expected_columns: list[str],
             numeric_columns: list[str]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "path": str(path.relative_to(ROOT)),
        "rows": 0,
        "columns": [],
        "target_column": target,
        "target_counts": {},
        "fraud_count": 0,
        "legitimate_count": 0,
        "target_missing": 0,
        "target_other_values": {},
        "missing_by_column": {},
        "numeric_summaries": {},
        "malformed_rows": 0,
        "expected_columns_missing": [],
        "unexpected_columns": [],
    }
    numeric = {
        column: {
            "count": 0, "sum": 0.0, "min": None, "max": None,
            "missing": 0, "invalid_numeric": 0, "non_finite": 0,
        }
        for column in numeric_columns
    }

    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None:
            raise ValueError(f"{path}: empty CSV or missing header")
        columns = [name.strip() for name in reader.fieldnames]
        result["columns"] = columns
        result["expected_columns_missing"] = sorted(set(expected_columns) - set(columns))
        result["unexpected_columns"] = sorted(set(columns) - set(expected_columns))
        result["missing_by_column"] = {name: 0 for name in columns}
        if target not in columns:
            raise ValueError(f"{path}: target column {target!r} is absent")

        target_counter: Counter[str] = Counter()
        for row in reader:
            result["rows"] += 1
            if None in row:
                result["malformed_rows"] += 1
            cleaned = {
                key.strip(): (value.strip() if isinstance(value, str) else value)
                for key, value in row.items()
                if isinstance(key, str)
            }
            for column in columns:
                value = cleaned.get(column)
                if value is None or value == "":
                    result["missing_by_column"][column] += 1

            label = cleaned.get(target)
            if label is None or label == "":
                result["target_missing"] += 1
            else:
                target_counter[label] += 1

            for column, summary in numeric.items():
                summarize_numeric(cleaned.get(column), summary)

    result["target_counts"] = dict(sorted(target_counter.items()))
    result["fraud_count"] = target_counter.get("1", 0)
    result["legitimate_count"] = target_counter.get("0", 0)
    result["target_other_values"] = {
        key: value for key, value in target_counter.items() if key not in {"0", "1"}
    }
    for column, summary in numeric.items():
        count = summary.pop("count")
        total = summary.pop("sum")
        summary["mean"] = total / count if count else None
        result["numeric_summaries"][column] = summary
    return result


def audit_dataset(name: str, spec: dict[str, Any]) -> dict[str, Any]:
    path = ROOT / spec["path"]
    if not path.is_file():
        raise FileNotFoundError(f"Dataset absent: {path}")
    actual_size = path.stat().st_size
    pointer = is_lfs_pointer(path)
    result: dict[str, Any] = {
        "name": name,
        "path": str(spec["path"]),
        "exists": True,
        "actual_size_bytes": actual_size,
        "expected_lfs_size_bytes": spec["size_bytes"],
        "is_lfs_pointer": pointer,
        "expected_sha256": spec["sha256"],
    }
    if pointer:
        result["status"] = "BLOCKED_LFS_POINTER"
        return result

    actual_sha = sha256_file(path)
    result["actual_sha256"] = actual_sha
    result["sha256_matches_lfs_oid"] = actual_sha == spec["sha256"]
    result["size_matches_lfs_object"] = actual_size == spec["size_bytes"]
    result.update(
        scan_csv(path, spec["target"], spec["expected_columns"], spec["numeric_columns"])
    )
    result["status"] = (
        "OK"
        if result["sha256_matches_lfs_oid"]
        and result["size_matches_lfs_object"]
        and not result["expected_columns_missing"]
        else "DATA_OR_SCHEMA_MISMATCH"
    )
    return result


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Audit des datasets réels",
        "",
        f"Date UTC : {report['generated_at_utc']}",
        "",
        "Audit en lecture seule. Les CSV originaux ne sont jamais modifiés.",
        "",
    ]
    for name in ("paysim", "creditcard"):
        data = report["datasets"].get(name, {})
        lines += [f"## {name}", ""]
        lines += [
            f"- Fichier : {data.get('path', 'inconnu')}",
            f"- Statut : **{data.get('status', 'ERROR')}**",
            f"- Taille locale : {data.get('actual_size_bytes', 'N/A'):,} octets",
            f"- Pointeur LFS : {data.get('is_lfs_pointer', 'N/A')}",
            f"- SHA-256 conforme à l'objet LFS : {data.get('sha256_matches_lfs_oid', 'N/A')}",
        ]
        if "rows" in data:
            lines += [
                f"- Lignes de données : {data['rows']:,}",
                f"- Colonnes : {len(data['columns'])}",
                f"- Cible : {data['target_column']}",
                f"- Fraudes (label 1) : {data['fraud_count']:,}",
                f"- Légitimes (label 0) : {data['legitimate_count']:,}",
                f"- Cible manquante : {data['target_missing']:,}",
                f"- Valeurs de cible non binaires : {data['target_other_values']}",
                f"- Lignes mal formées : {data['malformed_rows']:,}",
                f"- Colonnes attendues absentes : {data['expected_columns_missing']}",
                f"- Colonnes inattendues : {data['unexpected_columns']}",
                "",
                "### En-tête réel",
                "",
                ", ".join(data["columns"]),
                "",
                "### Valeurs manquantes",
                "",
                "| Colonne | Valeurs manquantes |",
                "|---|---:|",
            ]
            for column, count in data["missing_by_column"].items():
                lines.append(f"| {column} | {count:,} |")
            lines += [
                "",
                "### Résumés numériques",
                "",
                "| Colonne | Moyenne | Min | Max | Invalides |",
                "|---|---:|---:|---:|---:|",
            ]
            for column, summary in data["numeric_summaries"].items():
                lines.append(
                    f"| {column} | {summary['mean']} | {summary['min']} | "
                    f"{summary['max']} | {summary['invalid_numeric']} |"
                )
        lines.append("")
    lines += ["## Statut global", "", f"Audit complet : **{report['overall_status']}**", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit en lecture seule des deux datasets Git LFS réels."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "reports" / "data_audit",
        help="Répertoire des rapports JSON et Markdown.",
    )
    args = parser.parse_args()

    datasets: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for name, spec in EXPECTED.items():
        try:
            datasets[name] = audit_dataset(name, spec)
        except Exception as exc:
            errors[name] = f"{type(exc).__name__}: {exc}"

    statuses = [item.get("status") for item in datasets.values()]
    overall = (
        "OK"
        if len(datasets) == 2 and all(status == "OK" for status in statuses)
        else "INCOMPLETE_OR_FAILED"
    )
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "repository": "ELMANDOURIHAMZA/Fraude-detection",
        "branch_expected": "claude/fraud-detection-implementation",
        "datasets": datasets,
        "errors": errors,
        "overall_status": overall,
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.output_dir / "data_audit.json"
    markdown_path = args.output_dir / "data_audit.md"
    json_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"\nMarkdown report: {markdown_path}")
    print(f"JSON report: {json_path}")
    return 0 if overall == "OK" else 2


if __name__ == "__main__":
    sys.exit(main())
