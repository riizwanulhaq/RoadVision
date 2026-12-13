#!/usr/bin/env python3
"""Measure detector latency and throughput on the same video frames."""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from parktraffic.detection import Detector, preferred_device


def load_frames(path, count):
    import cv2
    cap = cv2.VideoCapture(path)
    frames = []
    while len(frames) < count:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    if not frames:
        raise RuntimeError(f"No frames could be read from {path}")
    return frames


def benchmark(detector, frames, imgsz, repeats):
    latencies = []
    detections = 0
    # One warm-up frame keeps model initialisation out of the measurement.
    detector.detect(frames[0], imgsz=imgsz)
    for _ in range(repeats):
        for frame in frames:
            started = time.perf_counter()
            detections += len(detector.detect(frame, imgsz=imgsz))
            latencies.append((time.perf_counter() - started) * 1000)
    mean_ms = statistics.fmean(latencies)
    return {
        "weights": detector.weights,
        "device": detector.device,
        "imgsz": imgsz,
        "frames_measured": len(latencies),
        "detections": detections,
        "mean_latency_ms": round(mean_ms, 2),
        "median_latency_ms": round(statistics.median(latencies), 2),
        "p95_latency_ms": round(sorted(latencies)[int(len(latencies) * 0.95) - 1], 2),
        "throughput_fps": round(1000.0 / mean_ms, 2),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", default="data/traffic_dense.mp4")
    parser.add_argument("--frames", type=int, default=30)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--models", nargs="+",
                        default=["yolov8n", "yolov8s", "models/yolov8n.onnx"])
    parser.add_argument("--output", default="results/runtime_benchmark.json")
    args = parser.parse_args()

    frames = load_frames(args.video, args.frames)
    rows = []
    for model in args.models:
        if model.endswith((".pt", ".onnx")):
            detector = Detector("yolov8n", confidence=0.20, weights=model,
                                device=args.device)
        else:
            detector = Detector(model, confidence=0.20, device=args.device)
        row = benchmark(detector, frames, args.imgsz, args.repeats)
        rows.append(row)
        print(json.dumps(row))
    report = {"video": args.video, "device_requested": args.device,
              "device_resolved": preferred_device(args.device), "results": rows}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved {output}")


if __name__ == "__main__":
    main()
