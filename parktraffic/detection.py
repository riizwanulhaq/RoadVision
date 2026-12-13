"""Interchangeable detector backends built on Ultralytics.

YOLOv8, YOLO11 and RT-DETR are served through the same interface.  A
fine-tuned checkpoint can be supplied directly, including checkpoints trained
with related vehicle labels such as ``motor`` or ``van``; those labels are
normalised to RoadVision's reporting classes.
"""
from __future__ import annotations

BACKENDS = {
    "yolov8n": "yolov8n.pt",
    "yolov8s": "yolov8s.pt",
    "yolov8m": "yolov8m.pt",
    "yolo11n": "yolo11n.pt",
    "yolo11s": "yolo11s.pt",
    "yolo11m": "yolo11m.pt",
    "rtdetr-l": "rtdetr-l.pt",
    "rtdetr-x": "rtdetr-x.pt",
}
VEHICLE_CLASSES = {"car", "motorcycle", "bus", "truck"}
CLASS_ALIASES = {
    "car": "car",
    "van": "car",
    "motorcycle": "motorcycle",
    "motorbike": "motorcycle",
    "motor": "motorcycle",
    "bus": "bus",
    "big bus": "bus",
    "small bus": "bus",
    "bus-l-": "bus",
    "bus-s-": "bus",
    "truck": "truck",
    "big truck": "truck",
    "mid truck": "truck",
    "small truck": "truck",
    "truck-l-": "truck",
    "truck-m-": "truck",
    "truck-s-": "truck",
    "truck-xl-": "truck",
}


def preferred_device(requested: str = "auto") -> str:
    """Resolve ``auto`` to CUDA, Apple MPS, or CPU in that order."""
    requested = (requested or "auto").lower()
    if requested != "auto":
        return requested
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except Exception:
        pass
    return "cpu"


class Detector:
    def __init__(self, backend="yolov8n", confidence=0.35, weights=None,
                 device="auto"):
        if backend not in BACKENDS and not weights:
            raise ValueError(
                f"Unknown backend '{backend}'. Choose from {sorted(BACKENDS)} "
                "or provide custom weights.")
        self.backend = backend
        self.confidence = confidence
        self.device = preferred_device(device)
        self.weights = weights or BACKENDS[backend]
        if backend.startswith("rtdetr") and not weights:
            from ultralytics import RTDETR
            self.model = RTDETR(self.weights)
        else:
            from ultralytics import YOLO
            self.model = YOLO(self.weights)
        self.names = self.model.names

    def _normalise(self, results, tracked=False):
        out = []
        if results.boxes is None:
            return out
        track_ids = results.boxes.id if tracked else [None] * len(results.boxes)
        if tracked and track_ids is None:
            return out
        for box, track_id in zip(results.boxes, track_ids):
            raw_name = str(self.names[int(box.cls[0])]).lower()
            class_name = CLASS_ALIASES.get(raw_name)
            if class_name not in VEHICLE_CLASSES:
                continue
            out.append({
                "box": [float(v) for v in box.xyxy[0]],
                "class_name": class_name,
                "confidence": float(box.conf[0]),
                "track_id": int(track_id) if track_id is not None else None,
            })
        return out

    def detect(self, frame, imgsz=640):
        """Return vehicle detections for one frame."""
        results = self.model.predict(
            frame, conf=self.confidence, imgsz=imgsz, device=self.device,
            verbose=False)[0]
        return self._normalise(results)

    def track(self, frame, tracker="botsort.yaml", imgsz=640):
        """Detect and track vehicles; detections gain a persistent track ID."""
        results = self.model.track(
            frame, conf=self.confidence, tracker=tracker, imgsz=imgsz,
            device=self.device, persist=True,
            verbose=False)[0]
        return self._normalise(results, tracked=True)
