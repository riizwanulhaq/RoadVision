#!/usr/bin/env python3
"""Evaluate a detector on a held-out split and record comparable metrics."""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from parktraffic.detection import preferred_device


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--weights", required=True)
    parser.add_argument("--data", required=True, help="YOLO dataset YAML")
    parser.add_argument("--split", choices=("val", "test"), default="test")
    parser.add_argument("--imgsz", type=int, default=960)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--output", default="results/detector_evaluation.json")
    args = parser.parse_args()

    from ultralytics import YOLO
    device = preferred_device(args.device)
    model = YOLO(args.weights)
    started = time.perf_counter()
    results = model.val(
        data=args.data, split=args.split, imgsz=args.imgsz,
        batch=args.batch, device=device, plots=True, verbose=True)
    elapsed = time.perf_counter() - started
    box = results.box
    names = results.names
    per_class = {}
    for index, class_id in enumerate(box.ap_class_index):
        per_class[str(names[int(class_id)])] = {
            "precision": round(float(box.p[index]), 4),
            "recall": round(float(box.r[index]), 4),
            "map50": round(float(box.ap50[index]), 4),
            "map50_95": round(float(box.ap[index]), 4),
        }
    report = {
        "weights": args.weights,
        "dataset": args.data,
        "split": args.split,
        "device": device,
        "imgsz": args.imgsz,
        "precision": round(float(box.mp), 4),
        "recall": round(float(box.mr), 4),
        "map50": round(float(box.map50), 4),
        "map50_95": round(float(box.map), 4),
        "per_class": per_class,
        "evaluation_seconds": round(elapsed, 2),
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
