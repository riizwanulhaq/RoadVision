"""Video pipeline: tracking, counting, parking, speed, events, and logs."""
from __future__ import annotations

import csv
import time
from collections import defaultdict
from pathlib import Path

from .annotate import draw_calibration, draw_detections
from .counting import LineCounter
from .detection import Detector
from .events import EventDetector, TrackHistory
from .geometry import HomographySpeed, bbox_bottom_center, bbox_center
from .parking import SlotOccupancy
from .plates import PlateVoter
from .speed import TrackSpeedEstimator
from .storage import Store


class Pipeline:
    def __init__(self, config, store=None, detector=None):
        self.cfg = config
        self.detector = detector or Detector(
            config.detector, config.confidence,
            weights=getattr(config, "detector_weights", "") or None,
            device=getattr(config, "device", "auto"))
        self.counter = LineCounter(config.counting_line, config.direction_names)
        self.slots = SlotOccupancy(config.slots)
        self.events = EventDetector(
            tuple(config.expected_direction), config.no_parking_zones,
            stopped_seconds=config.stopped_seconds,
            congestion_threshold=config.congestion_vehicle_threshold)
        self.speed = None
        self.speed_estimator = None
        if config.homography_image_points and config.homography_world_points:
            self.speed = HomographySpeed(config.homography_image_points,
                                         config.homography_world_points)
            self.speed_estimator = TrackSpeedEstimator(
                self.speed,
                speed_limit_kmh=getattr(config, "speed_limit_kmh", 60.0),
                window_seconds=getattr(config, "speed_window_seconds", 1.2),
                min_observations=getattr(config, "speed_min_observations", 4),
                max_plausible_kmh=getattr(
                    config, "max_plausible_speed_kmh", 220.0),
                image_points=config.homography_image_points)
        self.voter = PlateVoter()
        self.store = store
        self.histories = defaultdict(TrackHistory)
        self.slot_state = {}
        self._sessions = {}
        self._last_speed_log = {}
        self._overspeed_tracks = set()
        self.summary = {"frames": 0, "detections": 0, "events": []}

    def process_frame(self, frame, ts=None):
        ts = float(ts if ts is not None else time.time())
        dets = self.detector.track(frame, self.cfg.tracker, imgsz=self.cfg.imgsz)
        self.summary["frames"] += 1
        self.summary["detections"] += len(dets)
        speed_readings = []

        for det in dets:
            tid = det["track_id"]
            if tid is None:
                continue
            centre = bbox_center(det["box"])
            bottom = bbox_bottom_center(det["box"])
            self.histories[tid].add(ts, centre, bottom)

            if self.speed_estimator is not None:
                reading = self.speed_estimator.update(
                    tid, det["class_name"], det["box"], ts)
                if reading is not None:
                    det["speed_kmh"] = reading["speed_kmh"]
                    det["overspeed"] = reading["overspeed"]
                    speed_readings.append(reading)
                    self._record_speed(ts, reading)

            crossing = self.counter.update(tid, det["class_name"], centre)
            if crossing and self.store:
                self.store.add_count(
                    ts, crossing["class_name"], crossing["direction"])
                self.store.upsert_vehicle(tid, det["class_name"], ts)
            for event in self.events.check_track(
                    tid, self.histories[tid], now=ts):
                self._log_event(ts, event)

        for event in self.events.check_congestion(len(dets), now=ts):
            self._log_event(ts, event)
        occupancy = self.slots.evaluate(dets)
        self._update_sessions(occupancy, ts)
        if self.store:
            self.store.add_flow(ts, len(dets))
        return {
            "detections": dets,
            "occupancy": occupancy,
            "counts": self.counter.totals(),
            "speed_readings": speed_readings,
            "congestion": EventDetector.congestion_level(
                len(dets), self.cfg.congestion_vehicle_threshold),
        }

    def _record_speed(self, ts, reading):
        track_id = reading["track_id"]
        # The in-memory estimator keeps every reading for export.  SQLite gets
        # at most two rows per second for a vehicle, which is enough for the
        # dashboard without turning a long camera run into a huge table.
        if self.store and ts - self._last_speed_log.get(track_id, -1e9) >= 0.5:
            self.store.add_speed(
                ts, track_id, reading["class_name"], reading["speed_kmh"],
                reading["overspeed"])
            self._last_speed_log[track_id] = ts
        if reading["overspeed"] and track_id not in self._overspeed_tracks:
            self._overspeed_tracks.add(track_id)
            self._log_event(ts, {
                "type": "overspeed",
                "severity": "high",
                "track_id": track_id,
                "detail": (
                    f"Vehicle #{track_id} ({reading['class_name']}) estimated "
                    f"at {reading['speed_kmh']:.0f} km/h; limit "
                    f"{self.cfg.speed_limit_kmh:.0f} km/h."),
            })

    def _update_sessions(self, occupancy, ts):
        for slot_id, tid in occupancy.items():
            prev = self.slot_state.get(slot_id)
            if prev is None and tid is not None and self.store:
                self._sessions[slot_id] = self.store.open_session(
                    slot_id, tid, None, ts)
            elif prev is not None and tid is None and self.store \
                    and slot_id in self._sessions:
                self.store.close_session(self._sessions.pop(slot_id), ts)
            self.slot_state[slot_id] = tid

    def _log_event(self, ts, event):
        self.summary["events"].append(event)
        if self.store:
            self.store.add_event(
                ts, event["type"], event["severity"], event.get("track_id"),
                event["detail"])

    def speed_of(self, track_id, fps=None):
        """Mean estimated speed (km/h) for a track, or ``None``."""
        if self.speed_estimator is not None:
            for row in self.speed_estimator.summary()["tracks"]:
                if row["track_id"] == track_id:
                    return row["mean_speed_kmh"]
            return None
        if self.speed is None:
            return None
        points = self.histories[track_id].points
        if len(points) < 2:
            return None
        (t0, _, b0), (t1, _, b1) = points[0], points[-1]
        if t1 <= t0:
            return None
        return round(self.speed.speed_kmh(b0, b1, t1 - t0), 2)

    def speed_summary(self):
        if self.speed_estimator is None:
            return None
        return self.speed_estimator.summary()


def _write_speed_csv(path, observations):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["timestamp", "track_id", "class_name", "speed_kmh",
              "mean_speed_kmh", "max_speed_kmh", "overspeed",
              "world_x_m", "world_y_m"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in observations:
            writer.writerow({field: row.get(field) for field in fields})


def run_video(config, max_frames=None, store_path=None, output_video=None,
              speed_csv=None):
    """Process a video/camera source and return a measured run summary."""
    import cv2

    store = Store(store_path or config.db_path)
    pipe = Pipeline(config, store)
    source = int(config.source) if str(config.source).isdigit() else config.source
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        store.close()
        raise RuntimeError(f"Could not open source: {config.source}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    writer = None
    index = 0
    started = time.perf_counter()
    try:
        while True:
            ok, frame = cap.read()
            if not ok or (max_frames and index >= max_frames):
                break
            result = pipe.process_frame(frame, ts=index / fps)
            if output_video:
                annotated = frame.copy()
                draw_calibration(annotated, config.homography_image_points)
                draw_detections(
                    annotated, result["detections"],
                    speed_limit_kmh=getattr(config, "speed_limit_kmh", None))
                if writer is None:
                    output_path = Path(output_video)
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    height, width = annotated.shape[:2]
                    writer = cv2.VideoWriter(
                        str(output_path),
                        cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
                    if not writer.isOpened():
                        raise RuntimeError(
                            f"Could not create output video: {output_video}")
                writer.write(annotated)
            index += 1
    finally:
        cap.release()
        if writer is not None:
            writer.release()

    elapsed = max(time.perf_counter() - started, 1e-9)
    summary = dict(pipe.summary)
    summary["counts"] = pipe.counter.totals()
    summary["events"] = len(pipe.summary["events"])
    summary["source_fps"] = round(float(fps), 2)
    summary["processing_fps"] = round(index / elapsed, 2) if index else 0.0
    summary["speed"] = pipe.speed_summary()
    if speed_csv and pipe.speed_estimator is not None:
        _write_speed_csv(speed_csv, pipe.speed_estimator.observations)
        summary["speed_csv"] = str(speed_csv)
    if output_video:
        summary["output_video"] = str(output_video)
    store.close()
    return summary
