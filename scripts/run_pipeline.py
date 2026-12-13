#!/usr/bin/env python3
"""Run RoadVision on a configured video or camera source."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from parktraffic.config import Config
from parktraffic.pipeline import run_video

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/example.yaml")
    parser.add_argument("--max-frames", type=int, default=None)
    parser.add_argument("--output-video", default=None,
                        help="Write an annotated MP4 with track and speed labels")
    parser.add_argument("--speed-csv", default=None,
                        help="Write per-vehicle speed observations to CSV")
    args = parser.parse_args()
    cfg = Config.load(args.config)
    print(json.dumps(run_video(
        cfg, max_frames=args.max_frames, output_video=args.output_video,
        speed_csv=args.speed_csv), indent=2))
