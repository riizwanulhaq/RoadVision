import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient

import parktraffic.app as app_module
from parktraffic.app import create_app
from parktraffic.geometry import HomographySpeed
from parktraffic.live import LiveMonitor, resolve_source
from parktraffic.speed import TrackSpeedEstimator, validate_calibration
from parktraffic.storage import Store

IMAGE_POINTS = [[0, 100], [100, 100], [100, 0], [0, 0]]
WORLD_POINTS = [[0, 0], [10, 0], [10, 10], [0, 10]]


def test_track_speed_estimator_recovers_known_speed():
    estimator = TrackSpeedEstimator(
        HomographySpeed(IMAGE_POINTS, WORLD_POINTS), speed_limit_kmh=15)
    reading = None
    for index in range(11):
        bottom = 100 - index * 5  # 0.5 m every 0.1 s = 18 km/h
        reading = estimator.update(
            7, "car", [45, bottom - 10, 55, bottom], index / 10)
    assert reading["speed_kmh"] == pytest.approx(18.0, abs=0.2)
    assert reading["overspeed"] is True
    summary = estimator.summary()
    assert summary["measured_tracks"] == 1
    assert summary["overspeed_tracks"] == 1


def test_speed_estimator_ignores_vehicles_outside_calibrated_patch():
    estimator = TrackSpeedEstimator.from_rectangle(
        IMAGE_POINTS, 10, 10, speed_limit_kmh=50)
    for index in range(8):
        reading = estimator.update(
            3, "car", [145, 80 - index * 5, 155, 90 - index * 5], index / 10)
    assert reading is None
    assert estimator.summary()["measured_tracks"] == 0


def test_calibration_validation_rejects_bad_geometry():
    with pytest.raises(ValueError):
        validate_calibration([[0, 0], [1, 1], [2, 2], [3, 3]], 10, 20)
    with pytest.raises(ValueError):
        validate_calibration(IMAGE_POINTS, 0, 20)


def test_speed_storage_round_trip(tmp_path):
    store = Store(tmp_path / "speed.db")
    store.add_speed(1.0, 4, "car", 72.5, True)
    store.add_speed(1.5, 4, "car", 70.0, True)
    summary = store.speed_summary()
    assert summary["observations"] == 2
    assert summary["tracks"] == 1
    assert summary["max_speed_kmh"] == 72.5
    assert store.speed_observations()[0]["speed_kmh"] == 70.0
    store.close()


def test_live_source_validation():
    assert resolve_source("sample-dense")[1] == "sample-dense"
    assert resolve_source("0") == (0, "camera 0")
    assert resolve_source("rtsp://camera/stream")[1] == "network stream"
    with pytest.raises(ValueError):
        resolve_source("/etc/passwd")


class _MovingTracker:
    def __init__(self):
        self.calls = 0

    def track(self, frame, tracker=None, imgsz=640):
        self.calls += 1
        bottom = 620 - self.calls * 3
        return [{"box": [600.0, bottom - 70.0, 700.0, float(bottom)],
                 "class_name": "car", "confidence": 0.9, "track_id": 1}]


def test_live_monitor_processes_sample_and_reports_speed():
    monitor = LiveMonitor(detector_factory=_MovingTracker)
    monitor.start(
        source="sample-dense", imgsz=640, speed_limit_kmh=80,
        calibration_points=[[80 / 1280, 1], [1180 / 1280, 1],
                            [760 / 1280, 330 / 720], [430 / 1280, 330 / 720]],
        road_width_m=14, road_length_m=55)
    deadline = time.time() + 8
    status = monitor.status()
    while time.time() < deadline and status["frames_processed"] < 8:
        time.sleep(0.1)
        status = monitor.status()
    monitor.stop()
    assert status["error"] is None
    assert status["frames_processed"] >= 8
    assert status["vehicles_in_view"] == 1
    assert monitor.jpeg() is not None
    assert status["speed"]["measured_tracks"] == 1


def test_health_and_speed_api(tmp_path):
    client = TestClient(create_app(db_path=str(tmp_path / "api.db")))
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    speed = client.get("/api/speed")
    assert speed.status_code == 200
    assert "summary" in speed.json()


def test_traffic_video_returns_calibrated_speed(tmp_path, monkeypatch):
    import cv2
    import numpy as np

    clip = tmp_path / "speed.mp4"
    writer = cv2.VideoWriter(
        str(clip), cv2.VideoWriter_fourcc(*"mp4v"), 30, (640, 360))
    for _ in range(45):
        writer.write(np.zeros((360, 640, 3), dtype=np.uint8))
    writer.release()

    class Tracker:
        def __init__(self):
            self.calls = 0

        def track(self, frame, tracker=None, imgsz=640):
            self.calls += 1
            bottom = 330 - self.calls * 4
            return [{"box": [300.0, bottom - 40.0, 340.0, float(bottom)],
                     "class_name": "car", "confidence": 0.9, "track_id": 9}]

    monkeypatch.setattr(app_module, "_tracker", lambda: Tracker())
    client = TestClient(create_app(db_path=str(tmp_path / "video.db")))
    response = client.post(
        "/api/test/traffic-video",
        files={"file": ("speed.mp4", clip.read_bytes(), "video/mp4")},
        data={
            "calibration_points": "[[0.05,1],[0.95,1],[0.75,0.25],[0.25,0.25]]",
            "road_width_m": "10",
            "road_length_m": "40",
            "speed_limit_kmh": "30",
            "tracker_name": "bytetrack",
            "imgsz": "640",
        })
    assert response.status_code == 200
    data = response.json()
    assert data["tracker"] == "bytetrack"
    assert data["calibration"]["source"] == "points selected in the dashboard"
    assert data["speed"]["measured_tracks"] == 1
    assert data["speed"]["tracks"][0]["mean_speed_kmh"] > 0
    assert data["processing_fps"] > 0
