#!/usr/bin/env python3
"""Fine-tune a YOLO detector on a labelled vehicle dataset.

Example:
    python scripts/train_detector.py \
        --data configs/vehicle_dataset.example.yaml \
        --model yolov8s.pt --epochs 80 --imgsz 960

The dataset YAML should use separate train, validation, and test splits.
Validation is used for checkpoint selection; report final numbers from the
held-out test split with scripts/evaluate_detector.py.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from parktraffic.detection import preferred_device


def metric_summary(results):
    box = results.box
    return {
        "precision": round(float(box.mp), 4),
        "recall": round(float(box.mr), 4),
        "map50": round(float(box.map50), 4),
        "map50_95": round(float(box.map), 4),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="YOLO dataset YAML")
    parser.add_argument("--model", default="yolov8s.pt")
    parser.add_argument("--epochs", type=int, default=80)
    parser.add_argument("--imgsz", type=int, default=960)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--patience", type=int, default=20)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--project", default="runs/detector")
    parser.add_argument("--name", default="roadvision-vehicles")
    parser.add_argument("--freeze", type=int, default=0,
                        help="Freeze this many early layers; 0 trains all layers")
    parser.add_argument("--export-onnx", action="store_true")
    args = parser.parse_args()

    from ultralytics import YOLO
    device = preferred_device(args.device)
    model = YOLO(args.model)
    results = model.train(
        data=args.data, epochs=args.epochs, imgsz=args.imgsz,
        batch=args.batch, device=device, workers=args.workers,
        patience=args.patience, seed=args.seed, project=args.project,
        name=args.name, freeze=args.freeze or None, plots=True,
        save=True, val=True, verbose=True)
    save_dir = Path(results.save_dir)
    best = save_dir / "weights" / "best.pt"
    report = {
        "base_model": args.model,
        "dataset": args.data,
        "device": device,
        "epochs_requested": args.epochs,
        "imgsz": args.imgsz,
        "best_weights": str(best),
        "validation": metric_summary(results),
    }
    if args.export_onnx and best.exists():
        exported = YOLO(str(best)).export(format="onnx", imgsz=args.imgsz)
        report["onnx"] = str(exported)
    report_path = save_dir / "training_summary.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Summary: {report_path}")


if __name__ == "__main__":
    main()
