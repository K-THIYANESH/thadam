import hashlib
import json
from typing import Any

from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sqlalchemy.orm import Session

from ..core.models import EvaluationDataset, EvaluationRun


def compute_dataset_hash(records: list[dict[str, Any]]) -> str:
    canonical = json.dumps(records, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def check_split_leakage(db: Session, dataset_name: str, split: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    """Check whether any sample IDs or content hashes overlap with other splits of the same dataset."""
    other_splits = (
        db.query(EvaluationDataset)
        .filter(EvaluationDataset.name == dataset_name, EvaluationDataset.split != split)
        .all()
    )
    if not other_splits:
        return {"leakage_detected": False, "overlapping_samples": 0, "checked_against_splits": []}

    def _fp(rec: dict[str, Any]) -> str:
        key = str(rec.get("sha256") or rec.get("text") or rec.get("sample_id") or rec.get("id") or "")
        return hashlib.sha256(key.strip().lower().encode("utf-8")).hexdigest()

    current_fps = {_fp(r) for r in records}
    overlap_count = 0
    checked_names: list[str] = []
    for other in other_splits:
        checked_names.append(f"{other.split} (v{other.version})")
        other_recs = json.loads(other.records_json or "[]")
        other_fps = {_fp(r) for r in other_recs}
        overlap_count += len(current_fps & other_fps)

    return {
        "leakage_detected": overlap_count > 0,
        "overlapping_samples": overlap_count,
        "checked_against_splits": checked_names,
    }


def evaluate_predictions(
    db: Session,
    dataset: EvaluationDataset,
    model_name: str,
    model_version: str,
    predictions: list[dict[str, Any]] | None = None,
    created_by: str | None = None,
) -> dict[str, Any]:
    """Compute real scikit-learn metrics from actual model predictions against labeled records.

    If predictions are not supplied (e.g. model adapter is MODEL_UNAVAILABLE), metrics remain null.
    """
    records: list[dict[str, Any]] = json.loads(dataset.records_json or "[]")
    leakage = check_split_leakage(db, dataset.name, dataset.split, records)

    if not records:
        raise ValueError("Evaluation dataset contains zero records.")

    if not predictions:
        metrics = {
            "precision": None,
            "recall": None,
            "f1": None,
            "roc_auc": None,
            "pr_auc": None,
            "accuracy": None,
            "reason": f"No model predictions provided for '{model_name}' (MODEL_UNAVAILABLE or unexecuted).",
        }
        payload = {
            "dataset_id": dataset.id,
            "dataset_name": dataset.name,
            "dataset_version": dataset.version,
            "split": dataset.split,
            "provenance": dataset.provenance,
            "license_info": dataset.license_info,
            "model_name": model_name,
            "model_version": model_version,
            "sample_count": len(records),
            "leakage_check": leakage,
            "metrics": metrics,
            "confusion_matrix": None,
            "per_class": {},
            "false_positives": [],
            "false_negatives": [],
            "real_world_accuracy_claim": False,
            "limitations": [
                "No predictions were produced; metrics are intentionally null.",
                "Benchmark scores do not guarantee generalization to unseen real-world platforms or compression.",
            ],
        }
        run = EvaluationRun(
            id=f"eval_{hashlib.sha256((dataset.id + model_name).encode()).hexdigest()[:12]}",
            dataset_id=dataset.id,
            dataset_name=f"{dataset.name} ({dataset.split} v{dataset.version})",
            model_name=model_name,
            model_version=model_version,
            sample_count=len(records),
            metrics_json=json.dumps(payload),
            confusion_matrix_json="{}",
            error_analysis_json="{}",
            limitation="No predictions executed; metrics are null.",
            created_by=created_by,
        )
        db.add(run)
        db.commit()
        payload["evaluation_run_id"] = run.id
        return payload

    pred_by_id = {str(p.get("sample_id") or p.get("id")): p for p in predictions}
    y_true: list[int] = []
    y_pred: list[int] = []
    y_score: list[float] = []
    fps: list[dict[str, Any]] = []
    fns: list[dict[str, Any]] = []

    for idx, rec in enumerate(records):
        sid = str(rec.get("sample_id") or rec.get("id") or idx)
        if sid not in pred_by_id:
            continue
        p = pred_by_id[sid]
        gt = int(rec["label"])
        pr = int(p["predicted_label"])
        sc = p.get("score")
        y_true.append(gt)
        y_pred.append(pr)
        if sc is not None:
            y_score.append(float(sc))
        if gt == 0 and pr == 1:
            fps.append({"sample_id": sid, "score": sc, "note": rec.get("note", "")})
        elif gt == 1 and pr == 0:
            fns.append({"sample_id": sid, "score": sc, "note": rec.get("note", "")})

    if not y_true:
        raise ValueError("None of the prediction sample_ids matched the evaluation dataset records.")

    prec = round(float(precision_score(y_true, y_pred, zero_division=0)), 4)
    rec_val = round(float(recall_score(y_true, y_pred, zero_division=0)), 4)
    f1_val = round(float(f1_score(y_true, y_pred, zero_division=0)), 4)
    acc = round(sum(1 for a, b in zip(y_true, y_pred) if a == b) / len(y_true), 4)
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1]).tolist()

    roc_auc = None
    pr_auc = None
    if len(y_score) == len(y_true) and len(set(y_true)) == 2:
        roc_auc = round(float(roc_auc_score(y_true, y_score)), 4)
        pr_auc = round(float(average_precision_score(y_true, y_score)), 4)

    per_class = {}
    for cls_val, cls_name in [(0, "negative_0"), (1, "positive_1")]:
        c_prec = round(float(precision_score(y_true, y_pred, pos_label=cls_val, zero_division=0)), 4)
        c_rec = round(float(recall_score(y_true, y_pred, pos_label=cls_val, zero_division=0)), 4)
        c_f1 = round(float(f1_score(y_true, y_pred, pos_label=cls_val, zero_division=0)), 4)
        per_class[cls_name] = {
            "precision": c_prec,
            "recall": c_rec,
            "f1": c_f1,
            "support": sum(1 for v in y_true if v == cls_val),
        }

    metrics = {
        "accuracy": acc,
        "precision": prec,
        "recall": rec_val,
        "f1": f1_val,
        "roc_auc": roc_auc,
        "pr_auc": pr_auc,
    }
    error_analysis = {
        "false_positives_count": len(fps),
        "false_negatives_count": len(fns),
        "false_positives": fps[:25],
        "false_negatives": fns[:25],
    }
    payload = {
        "dataset_id": dataset.id,
        "dataset_name": dataset.name,
        "dataset_version": dataset.version,
        "split": dataset.split,
        "provenance": dataset.provenance,
        "license_info": dataset.license_info,
        "model_name": model_name,
        "model_version": model_version,
        "sample_count": len(y_true),
        "leakage_check": leakage,
        "metrics": metrics,
        "confusion_matrix": {"labels": [0, 1], "matrix": cm},
        "per_class": per_class,
        **error_analysis,
        "real_world_accuracy_claim": False,
        "limitations": [
            f"Evaluated strictly on '{dataset.name}' ({dataset.split} split v{dataset.version}).",
            "Benchmark performance may degrade under real-world social media recompression and distribution shift.",
        ],
    }
    import uuid
    run = EvaluationRun(
        id=f"eval_{uuid.uuid4().hex[:12]}",
        dataset_id=dataset.id,
        dataset_name=f"{dataset.name} ({dataset.split} v{dataset.version})",
        model_name=model_name,
        model_version=model_version,
        sample_count=len(y_true),
        metrics_json=json.dumps(payload),
        confusion_matrix_json=json.dumps({"labels": [0, 1], "matrix": cm}),
        error_analysis_json=json.dumps(error_analysis),
        limitation="; ".join(payload["limitations"]),
        created_by=created_by,
    )
    db.add(run)
    db.commit()
    payload["evaluation_run_id"] = run.id
    return payload
