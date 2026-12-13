# Evaluation protocol

The included test suite validates API startup, deterministic seed volume, investigation orchestration, evidence persistence, report versioning, selective re-investigation, and graph construction. `scripts/validate_dataset.py` validates 48 accounts, 180 posts, and ten scenarios. These are software acceptance checks against synthetic fixtures—not a measurement of real-world deepfake detection accuracy.

To publish model performance, integrate a licensed held-out benchmark, document splits and preprocessing, run a real pretrained model, and calculate frame/video-level metrics, precision, recall, F1, false-positive and false-negative rates. Report calibration only after a calibration study. Never infer real-world validity from synthetic scenario labels.
