"""Frame annotation shared by uploads, live monitoring, and exports."""
from __future__ import annotations

CLASS_COLOURS = {
    "car": (236, 122, 31),
    "motorcycle": (214, 51, 132),
    "bus": (32, 160, 90),
    "truck": (196, 116, 18),
}
OVERSPEED_COLOUR = (37, 51, 220)


def draw_detections(frame, detections, speed_limit_kmh=None):
    """Draw boxes with class, track ID and speed when known."""
    import cv2

    for det in detections:
        x1, y1, x2, y2 = (int(v) for v in det["box"])
        speed = det.get("speed_kmh")
        overspeed = bool(det.get("overspeed")) or (
            speed is not None and speed_limit_kmh is not None
            and speed > speed_limit_kmh)
        colour = OVERSPEED_COLOUR if overspeed else CLASS_COLOURS.get(
            det.get("class_name"), (236, 122, 31))
        cv2.rectangle(frame, (x1, y1), (x2, y2), colour, 2)

        parts = []
        if det.get("track_id") is not None:
            parts.append(f"#{det['track_id']}")
        parts.append(str(det.get("class_name", "vehicle")))
        if speed is not None:
            parts.append(f"{float(speed):.0f} km/h")
        label = " ".join(parts)
        scale = 0.44
        thickness = 1
        (text_w, text_h), baseline = cv2.getTextSize(
            label, cv2.FONT_HERSHEY_SIMPLEX, scale, thickness)
        label_y2 = max(text_h + baseline + 4, y1)
        label_y1 = label_y2 - text_h - baseline - 4
        label_x2 = min(frame.shape[1] - 1, x1 + text_w + 8)
        cv2.rectangle(frame, (x1, label_y1), (label_x2, label_y2), colour, -1)
        cv2.putText(frame, label, (x1 + 4, label_y2 - baseline - 2),
                    cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255),
                    thickness, cv2.LINE_AA)
    return frame


def draw_calibration(frame, points, label="calibrated road area"):
    """Outline the four-point road patch used for speed estimation."""
    import cv2
    import numpy as np

    if not points or len(points) != 4:
        return frame
    polygon = np.array([[int(x), int(y)] for x, y in points], dtype=np.int32)
    cv2.polylines(frame, [polygon], True, (31, 122, 236), 2, cv2.LINE_AA)
    return frame
