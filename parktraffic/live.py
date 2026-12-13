"""Continuous monitoring for a sample clip, camera, or network stream.

The monitor owns one detector/tracker session and publishes the newest
annotated JPEG plus a compact status snapshot.  Keeping that state in one
small class makes the HTTP layer straightforward and avoids mixing tracker
state with the one-off upload tests.
"""
from __future__ import annotations

import threading
import time
from collections import Counter
from pathlib import Path

from .annotate import draw_calibration, draw_detections
from .counting import LineCounter
from .geometry import bbox_center
from .speed import TrackSpeedEstimator

BASE = Path(__file__).resolve().parent.parent
SAMPLE_SOURCES = {
    "sample-dense": BASE / "data" / "traffic_dense.mp4",
    "sample-parking": BASE / "data" / "traffic.mp4",
}
TRACKERS = {"botsort": "botsort.yaml", "bytetrack": "bytetrack.yaml"}


def resolve_source(source: str):
    """Return an OpenCV source, rejecting arbitrary local file paths."""
    source = str(source or "sample-dense").strip()
    if source in SAMPLE_SOURCES:
        return str(SAMPLE_SOURCES[source]), source
    if source.isdigit():
        return int(source), f"camera {source}"
    if source.lower().startswith(("rtsp://", "http://", "https://")):
        return source, "network stream"
    raise ValueError(
        "Choose a bundled sample, a camera index, or an RTSP/HTTP stream URL.")


class LiveMonitor:
    def __init__(self, detector_factory=None):
        self._detector_factory = detector_factory
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._jpeg = None
        self._status = self._empty_status()

    @staticmethod
    def _empty_status():
        return {
            "running": False,
            "source": None,
            "frames_processed": 0,
            "vehicles_in_view": 0,
            "counts": {"total": 0},
            "processing_fps": 0.0,
            "latency_ms": None,
            "speed": None,
            "error": None,
        }

    def start(self, source="sample-dense", tracker="botsort", imgsz=640,
              speed_limit_kmh=80.0, calibration_points=None,
              road_width_m=14.0, road_length_m=55.0, loop=True):
        if tracker not in TRACKERS:
            raise ValueError("Tracker must be 'botsort' or 'bytetrack'.")
        resolved, label = resolve_source(source)
        self.stop()
        self._stop.clear()
        with self._lock:
            self._jpeg = None
            self._status = {**self._empty_status(), "running": True,
                            "source": label, "tracker": tracker}
        self._thread = threading.Thread(
            target=self._run,
            kwargs={
                "source": resolved, "label": label, "tracker": TRACKERS[tracker],
                "imgsz": int(imgsz), "speed_limit_kmh": float(speed_limit_kmh),
                "calibration_points": calibration_points,
                "road_width_m": float(road_width_m),
                "road_length_m": float(road_length_m), "loop": bool(loop),
            },
            name="roadvision-live-monitor", daemon=True)
        self._thread.start()
        return self.status()

    def stop(self):
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3.0)
        self._thread = None
        with self._lock:
            self._status["running"] = False
        return self.status()

    def status(self):
        with self._lock:
            return dict(self._status)

    def jpeg(self):
        with self._lock:
            return self._jpeg

    def _make_detector(self):
        if self._detector_factory is not None:
            return self._detector_factory()
        from .config import Config
        from .detection import Detector
        cfg = Config.load(BASE / "configs" / "example.yaml")
        # The live view favours responsiveness.  Offline analysis can still
        # select YOLOv8s or a fine-tuned checkpoint through the camera config.
        backend = cfg.detector if cfg.detector_weights else "yolov8n"
        return Detector(backend, 0.20,
                        weights=cfg.detector_weights or None, device=cfg.device)

    def _run(self, source, label, tracker, imgsz, speed_limit_kmh,
             calibration_points, road_width_m, road_length_m, loop):
        import cv2

        cap = None
        try:
            detector = self._make_detector()
            cap = cv2.VideoCapture(source)
            if not cap.isOpened():
                raise RuntimeError(f"Could not open {label}.")
            source_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            counter = None
            estimator = None
            scaled_points = None
            frame_index = 0
            processed = 0
            started = time.perf_counter()
            latest_speeds = {}

            while not self._stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    if loop and isinstance(source, str) and Path(source).exists():
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        frame_index = 0
                        counter = None
                        estimator = None
                        latest_speeds.clear()
                        continue
                    break
                height, width = frame.shape[:2]
                if counter is None:
                    line = [[0, int(height * 0.75)], [width, int(height * 0.75)]]
                    counter = LineCounter(
                        line, {"forward": "inbound", "reverse": "outbound"})
                    if calibration_points:
                        scaled_points = [
                            [float(x) * width, float(y) * height]
                            for x, y in calibration_points]
                        estimator = TrackSpeedEstimator.from_rectangle(
                            scaled_points, road_width_m, road_length_m,
                            speed_limit_kmh=speed_limit_kmh)

                frame_started = time.perf_counter()
                detections = detector.track(frame, tracker, imgsz=imgsz)
                timestamp = frame_index / source_fps
                for det in detections:
                    if det["track_id"] is None:
                        continue
                    counter.update(det["track_id"], det["class_name"],
                                   bbox_center(det["box"]))
                    if estimator is not None:
                        reading = estimator.update(
                            det["track_id"], det["class_name"], det["box"],
                            timestamp)
                        if reading is not None:
                            latest_speeds[det["track_id"]] = reading
                    reading = latest_speeds.get(det["track_id"])
                    if reading is not None:
                        det["speed_kmh"] = reading["speed_kmh"]
                        det["overspeed"] = reading["overspeed"]

                annotated = frame.copy()
                if scaled_points:
                    draw_calibration(annotated, scaled_points)
                draw_detections(annotated, detections,
                                speed_limit_kmh=speed_limit_kmh)
                ok, encoded = cv2.imencode(
                    ".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 82])
                processed += 1
                frame_index += 1
                elapsed = max(time.perf_counter() - started, 1e-9)
                by_class = Counter(d["class_name"] for d in detections)
                with self._lock:
                    if ok:
                        self._jpeg = encoded.tobytes()
                    self._status = {
                        "running": True,
                        "source": label,
                        "tracker": tracker.replace(".yaml", ""),
                        "frames_processed": processed,
                        "vehicles_in_view": len(detections),
                        "by_class": dict(by_class),
                        "counts": counter.totals(),
                        "processing_fps": round(processed / elapsed, 2),
                        "latency_ms": round(
                            (time.perf_counter() - frame_started) * 1000, 1),
                        "speed": estimator.summary() if estimator else None,
                        "error": None,
                    }
        except Exception as exc:  # surfaced through /api/live/status
            with self._lock:
                self._status["error"] = str(exc)
        finally:
            if cap is not None:
                cap.release()
            with self._lock:
                self._status["running"] = False
