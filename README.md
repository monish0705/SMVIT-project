<div align="center">

# CivicPulse AI

### AI-Powered Road Infrastructure Failure Intelligence, GeoProof Verification & Municipal Operations Platform

[![Live Deployment](https://img.shields.io/badge/Live%20App-smvit--project.vercel.app-167C80?style=for-the-badge&logo=vercel&logoColor=white)](https://smvit-project.vercel.app/)
[![ONNX Accuracy](https://img.shields.io/badge/ONNX%20Accuracy-92.17%25%20(5--Class%20India)-39866A?style=for-the-badge&logo=onnx&logoColor=white)](#-ai--computer-vision-pipeline)
[![Inference Speed](https://img.shields.io/badge/CPU%20Inference-2.06%20ms-3979B7?style=for-the-badge)](#-ai--computer-vision-pipeline)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI%20%2B%20PostgreSQL-172B3A?style=for-the-badge&logo=fastapi&logoColor=white)](#-tech-stack)
[![React PWA](https://img.shields.io/badge/Frontend-React%2018%20%2B%20Vite%20PWA-167C80?style=for-the-badge&logo=react&logoColor=white)](#-tech-stack)

**Live Production App:** [https://smvit-project.vercel.app/](https://smvit-project.vercel.app/) &nbsp;|&nbsp; **Full Project Report:** [CivicPulse_AI_Complete_Project_Report.pdf](./CivicPulse_AI_Complete_Project_Report.pdf)

> **Core Promise:** Turn scattered infrastructure observations into consolidated, evidence-backed incidents that municipal teams can inspect, prioritize, repair, and audit through verified closure.

</div>

---

## Why CivicPulse AI?

Traditional civic complaint portals act as passive grievance forms where duplicate reports pile up, GPS metadata is overwritten, priority is first-in-first-out, and contractors close tickets without visual proof. **CivicPulse AI** is built as an end-to-end municipal infrastructure operations engine for **Bengaluru road networks** (potholes, road cracks, surface damage, manhole depressions, and drainage defects) that enforces strict separation between:

`Submitted Complaint` &rarr; `Detected Potential Defect` &rarr; `Corroborated Incident` &rarr; `Field-Verified Incident` &rarr; `Reported Repair` &rarr; `Verified Resolution`

---

## Architecture & Cloud Topology

Both the **Vercel Serverless Python backend** and **Supabase PostgreSQL database** are co-located in **Mumbai, India** (`bom1` &harr; `ap-south-1`), with stateless inline JPEG persistence in PostgreSQL so uploaded evidence renders reliably across cold starts.

```mermaid
flowchart LR
  subgraph Client["Client Layer (Mobile-First PWA)"]
    UI["React 18 + Vite + Tailwind + Leaflet"]
    IDB["IndexedDB Offline Drafts + Service Worker v2"]
    COMP["Client Canvas Compression (>3.2 MB)"]
  end

  subgraph Edge["Vercel Edge (vercel.json Multi-Service)"]
    RW1["/api/* -> backend (bom1)"]
    RW2["/* -> frontend SPA"]
  end

  subgraph Backend["FastAPI + ML Engine (Python 3.12)"]
    AUTH["JWT + bcrypt RBAC"]
    ONNX["CivicPulse-MobileNetV3-RoadNet v4 (ONNX 2.06ms)"]
    GEO["GeoProof EXIF + SHA-256 + dHash"]
    RISK["5-Factor Risk + INR Cost Estimator"]
    SLA["Duplicate + 90-Day Repeat-Failure Tracker"]
    CMP["Before/After Repair Comparator"]
  end

  subgraph Data["Persistence Layer (ap-south-1)"]
    PG[("Supabase PostgreSQL\n10 Tables + Inline JPEG Bytes")]
    OBJ["Optional Supabase Storage / S3 / R2"]
  end

  Client --> Edge
  RW1 --> Backend
  Backend --> PG
  Backend -.-> OBJ
```

---

## 8-Stage Operational Workflow

```mermaid
flowchart LR
  S1["1. DISCOVER\nCamera / Gallery + GPS"] --> S2["2. ANALYZE\nONNX + Pixel CV"]
  S2 --> S3["3. CORRELATE\nDuplicates & 90d Repeat"]
  S3 --> S4["4. VERIFY\nOperator Triage"]
  S4 --> S5["5. PRIORITIZE\n5-Factor Risk + INR Cost"]
  S5 --> S6["6. INSPECT\nField Verification"]
  S6 --> S7["7. REPAIR\nAfter-Photo Proof"]
  S7 --> S8["8. VERIFY RESOLUTION\nHuman Sign-Off & Audit"]
```

- **Never Auto-Closes:** Contractor/inspector repair uploads move incidents to `resolution_pending_review` and trigger automated before/after visual comparison. Only an authorized **Operator** or **Administrator** can verify and close an incident.

---

## Role-Isolated Interfaces & Access Credentials

Production mode (`VITE_DEMO_MODE=false`) gates demo role switchers and protects privileged operations consoles with `<RoleGuard>` and server-side JWT role enforcement.

| Role | Default Email | Password | Dedicated Workspace & Features |
| :--- | :--- | :--- | :--- |
| **Citizen** | `citizen@gmail.com` *(or **Register Account** / public intake)* | `Citizen@CivicPulse2026!` | Mobile bottom-tab portal (`Home`, `Report`, `Map`, `My Reports`, `Profile`), offline IndexedDB drafts, reference tracking |
| **Field Inspector** | `inspector.kumar@bbmp.gov.in` | `Inspector@CivicPulse2026!` | Mobile inspector tabs (`Tasks`, `Map`, `Inspections`, `History`), work-order safety checklists, on-site verification & repair photo upload |
| **Operator** | `operator@civicpulse.ai` | `Operator@CivicPulse2026!` | Operations console (`Overview`, `Incidents`, `Incident Map`, `Review Queue`, `Work Orders`, `Analytics`, `Operations Assistant`, `Settings`) |
| **Administrator** | `admin@civicpulse.ai` *(Abhishek — Lead Director)* | `Admin@CivicPulse2026!` | Full Operations console + **Team Members** (`/users`) provisioning for 10+ staff accounts + live Risk Weight tuning |

---

## AI & Computer Vision Pipeline

### 1. Custom Indian-Trained 5-Class ONNX Model (`CivicPulse-MobileNetV3-RoadNet` v4.0.0)
Trained offline via [`backend/train_pothole_model.py`](./backend/train_pothole_model.py) using **MobileNetV3-Large** across **5 civic & road classes** (`normal_road`, `pothole`, `road_damage`, `garbage_dumping`, `non_road`) on **6,755 curated images across 6,641 unique scenes**—anchored in real Indian road & civic surveys (`vidishbijalwan/rdd2022-india-pothole-d40` + Mendeley `zndzygc3p3/2` Pune QR4Change Indian Roads & Garbage + `programmerrdai/road-issues-detection-dataset` + `sachinpatel21` + `atulyakumar98`, with **4,252** Roboflow cutout artifacts removed and **strict group-level splitting** for zero leakage)—exported to a self-contained **12.27 MB** ONNX model ([`pothole_mobilenetv3.onnx`](./backend/app/ml_models/pothole_mobilenetv3.onnx)):

| Metric | Measured Result | Details |
| :--- | :---: | :--- |
| **5-Class Validation Accuracy** | **92.17%** | Zero-leakage group-stratified split (`5,426` train / `1,329` unseen val scenes) |
| **Weighted F1 / Macro F1** | **0.9227 / 0.9175** | OvR Macro ROC-AUC: **0.9908** (`960-dim` MobileNetV3-Large backbone) |
| **CPU Inference Latency** | **2.06 ms** (avg) | ~3–6 ms full-frame classification; ~26–30 ms with batched 3&times;2 CNN crop boxes |
| **Multi-Civic Scope** | **5 Visual + Text Classes** | Visually detects Indian potholes, color cracks, and garbage heaps + keyword/category routing for Water Leaks & Streetlights |

<details>
<summary><strong>View 5-Class Zero-Leakage Validation Breakdown</strong></summary>

| Class Label | Precision | Recall | F1 Score | Val Support | Production Mapping |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`normal_road`** | 94.49% | 96.96% | 0.9571 | 230 | Intact Indian pavement (`other` with zero spurious CV boxes) |
| **`pothole`** | 95.77% | 89.12% | 0.9232 | 533 | `pothole` + batched 3&times;2 CNN spatial crop regions |
| **`road_damage`** | 75.00% | 85.98% | 0.8011 | 164 | `road_crack` / `surface_damage` (trained on color RDD2022 India cracks) |
| **`garbage_dumping`** | 95.31% | 98.39% | 0.9683 | 186 | Auto-detected `garbage_dumping` &rarr; BBMP waste clearance plan |
| **`non_road`** | 93.55% | 93.98% | 0.9376 | 216 | Non-road civic/urban scenes &rarr; category selector or triage |

</details>

### 2. Core Intelligence Engines
- **GeoProof Evidence Pipeline:** Separates `photo_exif` (EXIF DMS GPS & capture timestamp) from `device_gps_at_capture`, `device_gps_at_submission`, and `manual_map_pin`; computes SHA-256 + 64-bit dHash and burns a tamper-evident watermark banner.
- **5-Factor Risk Prioritization (Decoupled from Confidence):**
  $$\text{Risk} = 0.35 \cdot \text{Severity} + 0.25 \cdot \text{Exposure} + 0.20 \cdot \text{Criticality} + 0.10 \cdot \text{Hazard} + 0.10 \cdot \text{Time Unresolved}$$
- **Engineering Repair Cost Estimator:** Estimates defect footprint ($\text{m}^2$), recommended depth ($\text{mm}$), bituminous concrete/mix ($\text{kg}$), tack coat ($\text{L}$), crew size, and indicative INR budget (`₹`).
- **Contractor SLA & 90-Day Repeat-Failure Tracking:** Automatically detects new defects within `35m` of a repair closed within the last `90 days`, boosts priority (`+12`), and scores division/contractor SLA reliability (`/100`) in **Analytics**.
- **Read-Only Operations Assistant:** Executes deterministic SQL database tools to explain priority rankings, duplicate candidates, and pending repair audits.

---

## Live Production Benchmarks (`bom1` + Supabase)

| Optimization | Endpoint | Before | After |
| :--- | :--- | :---: | :---: |
| Mumbai `bom1` co-location + 18 SQL queries collapsed to 1 | `GET /api/incidents/stats` | 5,325.6 ms | **464.9 ms** (&gt;11&times; faster) |
| Eager `selectinload` (eliminated N+1) + `/thumbnail` list cards | `GET /api/incidents?limit=6` | 1,475.8 ms | **283.5 ms** (&gt;5&times; faster) |
| Fast 1-query schema/user check (removed redundant cold-start DDL) | `GET /api/health` | 556.7 ms | **288.7 ms** |

---

## Tech Stack

- **Frontend:** React 18.3, TypeScript 5.6, Vite 6.0, Tailwind CSS 3.4, React Router 6.28, React Leaflet 4.2, Lucide Icons, IndexedDB + Service Worker PWA
- **Backend:** Python 3.12, FastAPI 0.162, SQLAlchemy 2.1, Pydantic 2.14, `python-jose` (JWT), `passlib`/`bcrypt`, `httpx`
- **ML / CV:** ONNX Runtime 1.32, NumPy, Pillow 13.0 *(PyTorch/Torchvision/KaggleHub offline training only)*
- **Database & Hosting:** Supabase PostgreSQL (`psycopg2-binary`), SQLite fallback, Vercel Multi-Service (`vercel.json`)

---

## Repository Layout

```text
MINI-PROJECT/
├── backend/
│   ├── app/
│   │   ├── api/             # auth, reports, incidents, evidence, work_orders, location, copilot, audit, settings
│   │   ├── core/            # config, database (+ auto schema migration), security, bootstrap
│   │   ├── ml_models/       # pothole_mobilenetv3.onnx (12.27 MB) & model_metrics.json
│   │   ├── models/          # 10 SQLAlchemy tables (Incident, EvidenceAsset, Assessment, WorkOrder, etc.)
│   │   ├── schemas/         # Pydantic v2 contracts
│   │   └── services/        # fast_vision_onnx, image_analysis, geoproof, exif_parser, cost_estimator,
│   │                        # resolution_comparator, duplicate_detector, risk_calculator, storage_service
│   ├── tests/               # 16 pytest unit & API tests (isolated temp DB)
│   ├── train_pothole_model.py
│   ├── requirements.txt     # Lightweight production dependencies (Vercel-ready)
│   └── .env.example
├── frontend/
│   ├── public/              # manifest.webmanifest, sw.js (v2), SVG PWA icons
│   ├── src/
│   │   ├── components/      # Layout, Navbar, Sidebar, MapComponent, EvidenceGraphViewer, ImageCompareModal
│   │   ├── context/         # AuthContext (JWT + VITE_DEMO_MODE), PWAContext (offline draft sync)
│   │   ├── pages/           # Citizen, Field Inspector, Operator, and Admin views (16 pages)
│   │   └── services/        # Typed API client & IndexedDB offlineDrafts store
│   └── .env.example
├── vercel.json              # Multi-service routing (/api/* -> backend, /* -> frontend)
└── CivicPulse_AI_Complete_Project_Report.pdf
```

---

## Local Setup & Testing

### 1. Backend
```powershell
cd backend
python -m venv venv
.\venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env   # Configure DATABASE_URL or use local SQLite fallback
.\venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend
```powershell
cd frontend
npm install
npm run dev
```

### 3. Verification
```powershell
# Backend tests (16 passed)
cd backend
.\venv\Scripts\python.exe -m pytest -v

# Frontend TypeScript & production bundle
cd ..\frontend
npm run build
```

---

## Vercel Deployment Notes

Configure the following server-side Environment Variables in **Vercel Project Settings**:
- `DATABASE_URL` — PostgreSQL connection string (`postgresql://...`; automatically normalized to `postgresql+psycopg2://`)
- `SECRET_KEY` — Strong random JWT signing key
- `SEED_DEMO_DATA=false` — Pure real-world data mode
- *(Optional)* `STORAGE_BACKEND=supabase` (`SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `SUPABASE_BUCKET`) or `s3` for external object storage; otherwise compact thumbnails and GeoProof derivatives persist directly in PostgreSQL.
- *(Optional)* `OPENAI_API_KEY` / `GEMINI_API_KEY` for optional cloud multimodal enrichment alongside the primary local ONNX engine.
