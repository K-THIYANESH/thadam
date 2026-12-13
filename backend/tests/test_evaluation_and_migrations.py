import os
import subprocess
import sys
import tempfile
from pathlib import Path


def test_evaluation_metrics_leakage_and_honest_null(client, researcher_headers):
    # Create train split
    train = client.post(
        "/api/v1/evaluation/datasets",
        json={
            "name": "DeepfakeBenchmarkSample",
            "version": "1.0",
            "modality": "visual",
            "split": "train",
            "provenance": "Controlled research test fixture",
            "records": [
                {"sample_id": "s1", "label": 0, "sha256": "aaa111"},
                {"sample_id": "s2", "label": 1, "sha256": "bbb222"},
            ],
        },
        headers=researcher_headers,
    )
    assert train.status_code == 201

    # Create test split with 1 overlapping sha256 to verify leakage detection
    test_ds = client.post(
        "/api/v1/evaluation/datasets",
        json={
            "name": "DeepfakeBenchmarkSample",
            "version": "1.0",
            "modality": "visual",
            "split": "test",
            "provenance": "Controlled research test fixture",
            "records": [
                {"sample_id": "t1", "label": 0, "sha256": "ccc333"},
                {"sample_id": "t2", "label": 1, "sha256": "ddd444"},
                {"sample_id": "t3", "label": 1, "sha256": "bbb222"},  # leaked from train
                {"sample_id": "t4", "label": 0, "sha256": "eee555"},
            ],
        },
        headers=researcher_headers,
    )
    assert test_ds.status_code == 201
    ds_id = test_ds.json()["id"]

    # Unconfigured model -> null metrics
    null_run = client.post(
        "/api/v1/evaluation/run",
        json={"dataset_id": ds_id, "model_name": "unconfigured", "model_version": "none"},
        headers=researcher_headers,
    )
    assert null_run.status_code == 200
    assert null_run.json()["metrics"]["precision"] is None
    assert null_run.json()["leakage_check"]["leakage_detected"] is True
    assert null_run.json()["leakage_check"]["overlapping_samples"] == 1

    # Actual predictions -> real scikit-learn metrics
    real_run = client.post(
        "/api/v1/evaluation/run",
        json={
            "dataset_id": ds_id,
            "model_name": "test-eval-classifier",
            "model_version": "0.1",
            "predictions": [
                {"sample_id": "t1", "predicted_label": 0, "score": 0.1},
                {"sample_id": "t2", "predicted_label": 1, "score": 0.9},
                {"sample_id": "t3", "predicted_label": 0, "score": 0.4},  # FN
                {"sample_id": "t4", "predicted_label": 1, "score": 0.6},  # FP
            ],
        },
        headers=researcher_headers,
    )
    assert real_run.status_code == 200
    r = real_run.json()
    assert r["metrics"]["precision"] == 0.5
    assert r["metrics"]["recall"] == 0.5
    assert r["metrics"]["f1"] == 0.5
    assert r["metrics"]["roc_auc"] is not None
    assert r["metrics"]["pr_auc"] is not None
    assert r["confusion_matrix"]["matrix"] == [[1, 1], [1, 1]]
    assert r["false_positives_count"] == 1
    assert r["false_negatives_count"] == 1


def test_alembic_fresh_migration_runs_cleanly():
    backend_dir = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="thadam_alembic_") as tmp:
        db_path = Path(tmp) / "fresh.db"
        env = dict(os.environ)
        env["THADAM_DATABASE_URL"] = f"sqlite:///{db_path}"
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=str(backend_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, proc.stderr + proc.stdout
        assert db_path.is_file()
