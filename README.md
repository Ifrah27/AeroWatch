# AeroWatch

AeroWatch is a drone security analyst. It reads drone frames and telemetry in time order, logs what it sees with context from earlier in the day, raises alerts as they happen, and keeps a searchable index of every frame.

## Run the dashboard

```bash
python -m pip install -r requirements.txt
cd frontend && npm ci && npm run build && cd ..
python -m uvicorn aerowatch.api:app --port 8000
```

Open http://localhost:8000. The API reference is at http://localhost:8000/docs. Node 20.19 or newer is needed to build the frontend.

For frontend development, keep the API running and start `npm run dev` in `frontend/`. Vite proxies `/api` and `/media` to port 8000.

| Page | What it does |
| --- | --- |
| Overview | Patrol video, one-sentence summary, priority alerts, zone map and activity over time. |
| Videos | Real clips with tracked detections, summaries and moments. |
| Live replay | Feeds frames to the analyst one by one and accepts custom text frames. |
| Alerts | Evidence, recommended action and review status for each alert. |
| Event log | Filterable log with CSV export. |
| Frames | Search the index by object, keyword, zone and time. |
| Vehicles | Visit history for each tracked vehicle. |
| Assistant | Follow-up questions answered by the tool-using agent. |
| Rules | Turn rules on or off and tune thresholds for the replay. |
| Detection | Pipeline, detector comparison and VLM review results. |

Copy `.env.example` to `.env` and add a Groq or Gemini key for conversational answers. Without a key, questions are answered by keyword matching.

The detection results are already stored in `data/observations.json` and `data/frames/`, so the dashboard needs no GPU or model weights.

## Pipeline

```mermaid
flowchart LR
    A[4K drone keyframes] --> B[Aerial YOLO + COCO YOLO]
    A --> C[Align to reference view]
    B --> D[Assign objects to zones]
    C --> D
    D --> E[Link tracks]
    E --> F[VLM checks uncertain tracks]
    F --> G[VLM describes scenes]
    G --> H[(observations.json)]
    S[Simulated drill] --> I
    H --> I[Analyst: memory + rules]
    I --> J[(SQLite index)]
    J --> K[FastAPI]
    J --> L[Q&A agent with tools]
    L --> K
    K --> M[React dashboard]
```

| Module | Role |
| --- | --- |
| `aerowatch/meva.py` | Reads single keyframes out of the 26 GB archive with HTTP range requests. |
| `aerowatch/detect.py` | Runs and merges the two detectors, estimates vehicle colour. |
| `aerowatch/zones.py` | Carries hand-drawn zones to other frames with a SIFT homography. |
| `aerowatch/track.py` | Links objects that stay in place between frames. |
| `aerowatch/vision.py` | Verifies uncertain detections in batches of 12 and captions scenes. |
| `aerowatch/enrich.py` | Adds object attributes and an analysis of every frame. |
| `aerowatch/video.py` | Encodes video excerpts and tracks movement in them. |
| `aerowatch/context.py` | Writes context for frames, events and alerts. |
| `aerowatch/analyst.py` | Consumes one observation at a time and emits events and alerts. |
| `aerowatch/memory.py` | Keeps visits, presence spans and occupancy for the whole day. |
| `aerowatch/alerts.py` | Evaluates the rules in `data/rules.json`. |
| `aerowatch/index.py` | SQLite tables for frames, detections, events and alerts, plus FTS5. |
| `aerowatch/agent.py` | Plans tool calls against the index and answers from the results. |
| `aerowatch/api.py` | HTTP API for data, search, replay and questions. Also serves the built frontend. |
| `frontend/` | React and Vite dashboard. |

## Commands

```bash
python scripts/run_patrol.py --events     # re-analyse stored observations
python -m pytest -q

# Rerun perception from the source footage
python -m pip install -r requirements-vision.txt
python scripts/fetch_data.py
python scripts/perceive.py
python scripts/enrich.py
python scripts/fetch_video.py
python scripts/build_video.py
python scripts/compare_detectors.py
```

## Deploy

### Vercel

`vercel.json` builds the dashboard and serves images and video from the CDN. `api/index.py` runs the FastAPI backend as a serverless function, which keeps its working copy of the SQLite index in `/tmp`. Set `GROQ_API_KEY` or `GEMINI_API_KEY` in the project's environment variables.

```bash
vercel --prod
```

### Docker

One service serves both the API and the dashboard. Deploy the `Dockerfile` on any container host, such as Render, Railway or Fly.io, and set `GROQ_API_KEY` or `GEMINI_API_KEY` as an environment variable. The server listens on `$PORT`.

```bash
docker build -t aerowatch .
docker run -p 8000:8000 --env-file .env aerowatch
```

Keep `data/frames/`, `data/observations.json`, `data/videos.json` and `data/aerowatch.db` in the repository.

See `docs/DESIGN.md` for design decisions and results, and `data/SOURCES.md` for the dataset.
