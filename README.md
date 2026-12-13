# RoadVision — Parking and Traffic Monitoring System

RoadVision turns a traffic or parking camera into records for day-to-day monitoring: which slots are free, how many vehicles passed, how fast they were moving, which plates were read, and where something needs attention. It also covers the intersection around the camera — signal state, queues, red-light violations, and traffic-sign recognition.

![RoadVision tracking vehicles and estimating calibrated speeds](results/speed_demo.gif)

*Highway run with YOLOv8n, BoT-SORT tracking, and calibrated speed labels. The blue polygon marks the road area used for speed estimation.*

## Highlights

- **Live traffic monitor** for the bundled clips, a server camera, or an RTSP/HTTP stream, with annotated video, counts, speed estimates, processing FPS, and frame latency.
- **Calibrated speed estimation** using a four-point road-plane homography, ground-contact points, time-window smoothing, overspeed flags, per-track summaries, and CSV export.
- **Visual calibration** in the dashboard: choose a video, click the four corners of a known road rectangle, and enter its real width and length.
- **Parking monitoring** with slot polygons, occupancy, entry/exit sessions, duration, and overstay handling.
- **Traffic counting** by vehicle class and direction using BoT-SORT or ByteTrack.
- **Number-plate OCR** with perspective correction, multi-frame voting, confidence, and an explicit uncertain state for weak reads.
- **Event detection** for congestion, wrong-way movement, stopped vehicles in restricted areas, overspeed, and red-light violations.
- **Intersection tools** for signal-state recognition, queue measurement, and green-time recommendations for operator review.
- **Traffic-sign recognition** across the 43 GTSRB classes, with top-three predictions and a searchable inventory.
- **Flow forecasting** with an LSTM reported against a persistence baseline.
- **Detector experimentation** across YOLOv8, YOLO11, and RT-DETR, plus training, held-out evaluation, ONNX export, and runtime benchmarking scripts.
- **Upload and camera testing** for parking, traffic, plates, signals, and signs directly from the dashboard.

## How it works

```mermaid
flowchart LR
    A[Video file / camera / RTSP stream] --> B[Vehicle detector]
    B --> C[BoT-SORT or ByteTrack]
    C --> D[Counting line]
    C --> E[Road-plane calibration]
    E --> F[Speed + overspeed events]
    C --> G[Parking slots]
    C --> H[Events and queues]
    A --> I[Plate OCR]
    A --> J[Signal and sign recognition]
    D --> K[(SQLite records)]
    F --> K
    G --> K
    H --> K
    I --> K
    J --> K
    K --> L[FastAPI dashboard and API]
```

### Speed estimation

Speed is not calculated from a fixed pixels-per-metre value. A vehicle near the camera and a vehicle farther away do not move through the image at the same pixel rate, so RoadVision first maps the bottom centre of each tracked box onto the road plane:

1. Select four points forming a rectangle on the road.
2. Enter the rectangle's real width and length in metres.
3. Convert each vehicle's ground-contact point through the homography.
4. Estimate speed over a short time window using the median segment speed, which reduces the effect of one loose detection box.
5. Smooth the displayed value, retain the track mean/maximum, and flag vehicles above the configured limit.

Each camera keeps its own calibration, so the road geometry can be adjusted whenever the viewpoint changes.

## Quick start

```bash
git clone https://github.com/riizwanulhaq/RoadVision.git
cd RoadVision
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn parktraffic.app:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>.

Detector weights are downloaded by Ultralytics on first use. The trained sign classifier and a YOLOv8n ONNX export are included in `models/`.

To load the dashboard with the included sample outputs:

```bash
python scripts/seed_demo.py
```

### Docker

```bash
docker compose up --build
```

The dashboard is then available at <http://127.0.0.1:8000>, with a health check at `/api/health`.

## Using the dashboard

The sidebar contains Overview, Parking, Traffic, Plates, Events, Forecast, Intersection, and Signs. It collapses to an icon rail on desktop and becomes an off-canvas drawer on a phone.

### Live monitor

In the Traffic view, choose one of the bundled clips, a server camera index, or an RTSP/HTTP stream. Select BoT-SORT or ByteTrack, set the speed limit, and start the monitor. The annotated stream shows track IDs, classes, and speed labels; the panels below it report vehicles in view, line crossings, processing FPS, latency, median speed, fastest estimate, and overspeed tracks.

### Test your own video

Upload an MP4 in the Traffic view. Before analysing it, you can click four road points on the preview frame:

1. near-left
2. near-right
3. far-right
4. far-left

Enter the road patch width and length, the speed limit, tracker, and image size. The result includes the annotated final frame, counts by class and direction, a per-vehicle speed table, processing FPS, and the calibration that was used. If you do not select points, the highway calibration is scaled to the uploaded video.

Parking, plate, signal, and sign views also accept uploads or a browser-camera capture. Plate, sign, and signal test results are added to their dashboard lists.

## Command-line pipeline

Run the configured pipeline on a video or camera:

```bash
python scripts/run_pipeline.py --config configs/eval_dense.yaml
```

Write an annotated video and the underlying speed observations:

```bash
python scripts/run_pipeline.py \
  --config configs/eval_dense.yaml \
  --output-video results/annotated.mp4 \
  --speed-csv results/speed_observations.csv
```

The dense-highway configuration includes calibration for `data/traffic_dense.mp4`. Set new road points when using a different camera view.

## Detector training and evaluation

RoadVision supports the included YOLO and RT-DETR backends as well as custom fine-tuned checkpoints. The training and evaluation workflow is included for adapting the detector to a specific camera or road environment.

Copy the dataset template and point it at labelled train, validation, and test splits:

```bash
cp configs/vehicle_dataset.example.yaml configs/vehicle_dataset.yaml
```

Train:

```bash
python scripts/train_detector.py \
  --data configs/vehicle_dataset.yaml \
  --model yolov8s.pt \
  --epochs 80 \
  --imgsz 960 \
  --export-onnx
```

Evaluate the selected checkpoint on the held-out test split:

```bash
python scripts/evaluate_detector.py \
  --weights runs/detector/roadvision-vehicles/weights/best.pt \
  --data configs/vehicle_dataset.yaml \
  --split test \
  --imgsz 960
```

The evaluation report contains precision, recall, mAP50, mAP50–95, and per-class results. Validation data should select the checkpoint; test data should be reserved for the final report.

To use the checkpoint in RoadVision, set this in a camera configuration:

```yaml
detector_weights: runs/detector/roadvision-vehicles/weights/best.pt
device: auto  # auto, cpu, cuda, or mps
```

Related labels from other vehicle datasets, such as `motor` and `van`, are normalised to RoadVision's reporting classes.

Export a detector to ONNX:

```bash
python scripts/export_onnx.py --backend yolov8n --imgsz 640
```

Benchmark detector latency on the same frames:

```bash
python scripts/benchmark_runtime.py \
  --video data/traffic_dense.mp4 \
  --models yolov8n yolov8s models/yolov8n.onnx
```

## Results

### Highway speed run

The animation at the top uses the first 210 frames of the 1280×720 highway clip, processed with YOLOv8n at image size 640 and BoT-SORT on CPU.

| Measure | Result |
| --- | ---: |
| Frames processed | 210 |
| Tracked detections | 3,007 |
| Vehicles counted across the line | 23 |
| Tracks with a calibrated speed | 32 |
| Speed observations | 1,347 |
| Median track speed | 56.5 km/h |
| Fastest track estimate | 105.4 km/h |
| Tracks above the 80 km/h limit | 1 |
| End-to-end processing rate | 7.15 FPS |

### Detector runtime

Detector inference on 40 frames from the dense highway clip at image size 640 on CPU.

| Model | Mean latency | Throughput | Detections |
| --- | ---: | ---: | ---: |
| YOLOv8n PyTorch | 87.9 ms | 11.38 FPS | 872 |
| YOLOv8s PyTorch | 177.6 ms | 5.63 FPS | 950 |
| YOLOv8n ONNX Runtime | 262.5 ms | 3.81 FPS | 878 |

PyTorch gave the best CPU throughput in this run. ONNX export is available for deployment runtimes that prefer that format.

### Detector comparison

On 30 held-out frames from the dense highway footage at confidence 0.20, YOLOv8s at image size 1280 produced the highest YOLO detection rate: 28.53 detections per frame at 0.81 FPS on the benchmark CPU. YOLOv8n at the same image size produced 27.30 detections per frame at 2.33 FPS.

The full comparison also includes YOLO11 and RT-DETR in `results/detector_benchmark.json`.

For low-resolution footage, the practical presets are:

- **Accuracy first:** YOLOv8s, image size 1280, confidence 0.20.
- **Faster:** YOLOv8n, image size 1280, confidence 0.20.
- **Live dashboard:** YOLOv8n, image size 640 for responsive streaming.

### Other modules

| Module | Result | Evaluation |
| --- | --- | --- |
| Counting logic | 7/7 crossings correct by class and direction | Known-crossing track set |
| Parking occupancy | 9/9 labelled bays correct | Edge-truncated vehicles remain difficult |
| Sign classifier | 0.806 top-1 accuracy | Full GTSRB held-out test split, 12,630 images |
| Flow forecasting | LSTM MAE 8.50; persistence MAE 8.46 | Traffic-pattern series |
| Signal timing | Adaptive mean delay 25.4 s; fixed timing 258.3 s | Junction timing model |
| Plate OCR | Multi-frame reads with confidence scores | Dashboard plate images |

## API

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | Service, detector, device, and live-monitor state |
| `GET /api/overview` | Dashboard totals and congestion |
| `GET /api/slots` | Parking-slot state |
| `GET /api/counts` | Counts by class and direction |
| `GET /api/speed` | Stored speed summary and observations |
| `GET /api/plates` | Search plate reads |
| `GET /api/events` | Recorded events |
| `GET /api/forecast` | Flow forecast and baseline metrics |
| `GET /api/intersection` | Signal, queues, recommendations, and violations |
| `GET /api/signs` | Search recognised signs |
| `POST /api/live/start` | Start the live monitor |
| `POST /api/live/stop` | Stop the live monitor |
| `GET /api/live/status` | Live counts, speeds, FPS, and latency |
| `GET /api/live/stream` | Annotated MJPEG stream |
| `POST /api/test/traffic-video` | Analyse an uploaded traffic clip |
| `POST /api/test/parking-image` | Analyse a parking image |
| `POST /api/test/plate-image` | Read a plate from an image |
| `POST /api/test/sign-image` | Recognise a traffic sign |
| `POST /api/test/signal-image` | Classify a traffic light |

CSV exports are available for counts, speeds, plates, events, and signs under `/api/export/`.

## Configuration

Each camera is described in YAML. The important fields are:

```yaml
source: data/traffic_dense.mp4
detector: yolov8s
detector_weights: ""       # optional fine-tuned checkpoint
device: auto
confidence: 0.20
imgsz: 1280
tracker: botsort.yaml      # or bytetrack.yaml
counting_line: [[0, 540], [1280, 540]]
homography_image_points: [[80, 720], [1180, 720], [760, 330], [430, 330]]
homography_world_points: [[0, 0], [14, 0], [14, 55], [0, 55]]
speed_limit_kmh: 80
```

Parking-slot polygons, no-parking zones, signal crop, stop line, lane polygons, and database path live in the same file. A new camera should need new geometry, not new code.

## Project layout

```text
parktraffic/     detection, tracking pipeline, speed, parking, counting,
                 events, plates, signals, signs, forecasting, live monitor,
                 storage, and FastAPI application
configs/         camera configurations and detector-dataset template
scripts/         pipeline, seeding, detector training/evaluation,
                 runtime benchmarking, sign training, and ONNX export
templates/       dashboard page
static/          dashboard CSS and JavaScript
tests/           pytest suite
data/            bundled sample videos and parking image
models/          trained sign classifier and ONNX detector export
results/         demo media, benchmark outputs, and evaluation summaries
```

## Tests

```bash
python -m pytest tests -q
```

The current suite contains **54 passing tests**, covering geometry and speed estimation, calibration validation, counting, parking sessions, events, plate voting, forecasting, signal logic, sign classification, storage, live monitoring, API endpoints, and the upload workflows.

## Deployment notes

- Set the road calibration for each camera view before using speed and overspeed records.
- An oblique camera view gives the detector and tracker more vehicle detail than a directly overhead view.
- Plate reads include confidence scores, with weak reads marked for review.
- CPU processing handles the live dashboard at moderate frame rates. Multi-camera deployments are better suited to a GPU or an optimised edge runtime.

## Roadmap

- Expand detector training profiles for additional camera viewpoints.
- Add field calibration profiles for fixed roadside cameras.
- Add tracking-quality reports with MOTA, IDF1, and ID-switch counts.
- Add a dedicated plate detector ahead of the OCR stage.
- Support multiple simultaneous camera sessions with per-camera calibration and records.
