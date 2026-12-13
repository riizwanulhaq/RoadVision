"""Calibrated vehicle-speed estimation from tracked ground-contact points.

The estimator deliberately works in road-plane coordinates rather than raw
pixels.  A four-point homography maps the bottom centre of each vehicle box
to metres on the road surface, after which a short time window is used to
suppress detector jitter.  This keeps near and far vehicles on the same
physical scale and makes the calibration explicit instead of hiding it in a
single pixels-per-metre constant.
"""
from __future__ import annotations

import math
import statistics
from collections import defaultdict, deque
from dataclasses import dataclass


def rectangle_world_points(width_m: float, length_m: float) -> list[list[float]]:
    """World points for a rectangular road patch.

    The matching image points must be supplied in this order:
    near-left, near-right, far-right, far-left.
    """
    if width_m <= 0 or length_m <= 0:
        raise ValueError("Road width and length must both be positive.")
    return [[0.0, 0.0], [float(width_m), 0.0],
            [float(width_m), float(length_m)], [0.0, float(length_m)]]


def validate_calibration(image_points, width_m: float, length_m: float):
    """Validate four image points and return ``(image, world)`` point lists."""
    if image_points is None or len(image_points) != 4:
        raise ValueError("Calibration needs exactly four image points.")
    points = []
    for point in image_points:
        if len(point) != 2:
            raise ValueError("Each calibration point must contain x and y.")
        x, y = float(point[0]), float(point[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError("Calibration points must be finite numbers.")
        points.append([x, y])

    # A repeated point or a nearly straight line makes the homography
    # unstable, so reject it before OpenCV has to guess.
    if len({(round(x, 3), round(y, 3)) for x, y in points}) != 4:
        raise ValueError("Calibration points must be distinct.")
    area = abs(sum(
        points[i][0] * points[(i + 1) % 4][1]
        - points[(i + 1) % 4][0] * points[i][1]
        for i in range(4))) / 2.0
    if area < 100.0:
        raise ValueError("Calibration points cover too small an area.")
    return points, rectangle_world_points(width_m, length_m)


@dataclass
class _TrackState:
    class_name: str
    points: deque
    readings: deque
    smoothed_kmh: float | None = None
    last_seen: float = 0.0
    overspeed_reported: bool = False


class TrackSpeedEstimator:
    """Estimate a robust speed for every tracked vehicle.

    Parameters mirror the choices an operator would make for a fixed camera:
    the road-plane homography, the posted limit, how much recent motion to
    consider, and the largest speed that should be treated as plausible.
    """

    def __init__(self, homography, speed_limit_kmh: float = 60.0,
                 window_seconds: float = 1.2, min_observations: int = 4,
                 max_plausible_kmh: float = 220.0,
                 stale_after_seconds: float = 5.0,
                 image_points=None):
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive.")
        if min_observations < 2:
            raise ValueError("min_observations must be at least 2.")
        self.homography = homography
        self.speed_limit_kmh = float(speed_limit_kmh)
        self.window_seconds = float(window_seconds)
        self.min_observations = int(min_observations)
        self.max_plausible_kmh = float(max_plausible_kmh)
        self.stale_after_seconds = float(stale_after_seconds)
        self.image_points = image_points
        self._tracks: dict[int, _TrackState] = {}
        self.observations: list[dict] = []

    @classmethod
    def from_rectangle(cls, image_points, width_m, length_m, **kwargs):
        from .geometry import HomographySpeed
        image, world = validate_calibration(image_points, width_m, length_m)
        return cls(HomographySpeed(image, world), image_points=image, **kwargs)

    def update(self, track_id: int, class_name: str, box, timestamp: float):
        """Add one tracked box and return its current reading, if available."""
        timestamp = float(timestamp)
        self._drop_stale(timestamp)
        ground_point = ((float(box[0]) + float(box[2])) / 2.0, float(box[3]))
        if self.image_points:
            from .geometry import point_in_polygon
            if not point_in_polygon(ground_point, self.image_points):
                return None
        world_point = self.homography.to_world(ground_point)
        if not all(math.isfinite(v) for v in world_point):
            return None

        state = self._tracks.get(track_id)
        if state is None:
            state = _TrackState(class_name=class_name, points=deque(),
                                readings=deque(maxlen=300))
            self._tracks[track_id] = state
        state.class_name = class_name
        state.last_seen = timestamp

        # A tracker can occasionally emit the same vehicle twice for one
        # timestamp.  Keep the newest position for that instant.
        if state.points and abs(state.points[-1][0] - timestamp) < 1e-9:
            state.points[-1] = (timestamp, world_point)
        else:
            state.points.append((timestamp, world_point))
        while len(state.points) > 2 and timestamp - state.points[0][0] > self.window_seconds:
            state.points.popleft()

        if len(state.points) < self.min_observations:
            return None
        speed = self._window_speed(state.points)
        if speed is None:
            return None

        if state.smoothed_kmh is None:
            state.smoothed_kmh = speed
        else:
            # Recent motion should dominate, but one noisy box should not
            # make the displayed speed jump.
            state.smoothed_kmh = 0.55 * state.smoothed_kmh + 0.45 * speed
        current = round(float(state.smoothed_kmh), 1)
        state.readings.append(current)
        reading = {
            "track_id": int(track_id),
            "class_name": class_name,
            "speed_kmh": current,
            "mean_speed_kmh": round(statistics.fmean(state.readings), 1),
            "max_speed_kmh": round(max(state.readings), 1),
            "samples": len(state.readings),
            "overspeed": current > self.speed_limit_kmh,
            "timestamp": round(timestamp, 3),
            "world_x_m": round(float(world_point[0]), 2),
            "world_y_m": round(float(world_point[1]), 2),
        }
        self.observations.append(reading)
        return reading

    def _window_speed(self, points):
        duration = points[-1][0] - points[0][0]
        if duration < 0.12:
            return None
        segment_speeds = []
        travelled = 0.0
        for (t0, p0), (t1, p1) in zip(points, list(points)[1:]):
            dt = t1 - t0
            if dt < 0.02:
                continue
            distance = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            travelled += distance
            speed = distance / dt * 3.6
            if speed <= self.max_plausible_kmh:
                segment_speeds.append(speed)
        if not segment_speeds:
            return None
        if travelled < 0.15:
            return 0.0
        # The median segment is much less sensitive to a single loose box
        # than either the first-to-last displacement or a plain mean.
        speed = statistics.median(segment_speeds)
        return speed if speed <= self.max_plausible_kmh else None

    def _drop_stale(self, now: float):
        stale = [tid for tid, state in self._tracks.items()
                 if now - state.last_seen > self.stale_after_seconds]
        for tid in stale:
            # Keep the state: its readings are part of the final summary even
            # after the vehicle leaves.  Only its motion window is cleared.
            self._tracks[tid].points.clear()

    def summary(self) -> dict:
        tracks = []
        for track_id, state in sorted(self._tracks.items()):
            if not state.readings:
                continue
            mean_speed = statistics.fmean(state.readings)
            max_speed = max(state.readings)
            tracks.append({
                "track_id": int(track_id),
                "class_name": state.class_name,
                "mean_speed_kmh": round(mean_speed, 1),
                "median_speed_kmh": round(statistics.median(state.readings), 1),
                "max_speed_kmh": round(max_speed, 1),
                "samples": len(state.readings),
                "overspeed": max_speed > self.speed_limit_kmh,
            })
        tracks.sort(key=lambda row: row["max_speed_kmh"], reverse=True)
        means = [row["mean_speed_kmh"] for row in tracks]
        return {
            "speed_limit_kmh": self.speed_limit_kmh,
            "measured_tracks": len(tracks),
            "observations": len(self.observations),
            "mean_speed_kmh": round(statistics.fmean(means), 1) if means else None,
            "median_track_speed_kmh": round(statistics.median(means), 1) if means else None,
            "max_speed_kmh": max((row["max_speed_kmh"] for row in tracks), default=None),
            "overspeed_tracks": sum(1 for row in tracks if row["overspeed"]),
            "tracks": tracks,
        }
