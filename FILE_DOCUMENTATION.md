# VisionProQC — File and Folder Documentation

This document lists the repository files and a short description of their purpose. Use this as a quick reference to understand the project layout and responsibilities of files and folders.

## Root files
- `.gitignore`: Git ignore rules for virtualenvs, model weights, data, and build outputs.
- `JETSON_DEPLOYMENT.md`: Instructions/notes for deploying the project to a Jetson device.
- `README.md`: Project overview and setup/run instructions for VisionProQC.
- `deploy_jetson.sh`: Shell script to automate deployment to Jetson platforms.
- `start_app_mac.sh`: Script to start the app on macOS.
- `start_app.bat`: Script to start the app on Windows (batch script).

## `backend/`
Top-level backend application code, data, scripts and model assets.

### `backend/app/`
- `__init__.py`: Package marker for backend application.
- `main.py`: Application entrypoint (likely runs the FastAPI/Flask server or similar).

#### `backend/app/api/` (HTTP API endpoints)
- `__init__.py`: Package marker for API module.
- `auth.py`: Authentication endpoints and auth helpers (login, token handling).
- `cad_upload.py`: Endpoints to upload CAD files (STEP/STL) and handling uploads.
- `detections.py`: Endpoints that return detection results or manage detection operations.
- `inference_api.py`: Endpoints to trigger or query model inference jobs.
- `live_stream.py`: Endpoints for streaming live inspection frames or video.
- `logs_api.py`: Endpoints to access system or inspection logs.
- `models_api.py`: Endpoints to manage ML models (list, upload, download, delete).
- `reports.py`: Endpoints to generate or retrieve inspection reports.
- `settings.py`: API endpoints or utilities to read/update application settings (tolerances etc.).

#### `backend/app/core/`
- `__init__.py`: Package marker.
- `config.py`: Application configuration (environment variables, constants, paths).

#### `backend/app/db/` (database utilities)
- `__init__.py`: Package marker.
- `database.py`: DB connection and ORM setup (SQLAlchemy engine, session maker).
- `init_db.py`: DB initialization / migration helpers / seed data utilities.
- `session.py`: DB session helpers (scoped session wrappers).

#### `backend/app/models/` (ORM / data models)
- `__init__.py`: Package marker for models.
- `all_models.py`: ORM model definitions or aggregated model imports used across app.
- `cad_file.py`: ORM model for CAD file metadata and storage references.

#### `backend/app/services/` (business logic)
- `__init__.py`: Package marker.
- `auto_train_service.py`: Service that handles automated training workflows (dataset prep, launching train jobs).
- `cad_metrology.py`: CAD metrology utilities (measurement extraction from CAD or meshes).
- `defect_generator.py`: Synthetic defect generation utilities for dataset augmentation.
- `freecad_geometry.py`: Geometry helpers using FreeCAD (parsing, transformations).
- `geometry_service.py`: Geometry-related business logic and helpers.
- `inference_service.py`: Service to run model inference and processing of results.
- `inspection_decision.py`: Logic to decide pass/fail based on detection outputs and tolerances.
- `logging_service.py`: Centralized logging helpers and log formatting/storage.
- `metrology_tracker.py`: Tracking of measured values over runs or parts.
- `render_service.py`: Rendering CAD/models to images for inspection or dataset creation.
- `report_generator.py`: Generate human-readable inspection reports (PDF/HTML/JSON).
- `synthetic_generator.py`: Higher-level synthetic dataset generation orchestration.
- `yolo_formatter.py`: Helpers to convert annotations/detections to YOLO format.

### `backend/data/`
- `cad_dump.txt`: Raw or exported CAD data dump (for debugging or import).
- `db_schema.txt`: Database schema notes or SQL schema export.
- `industrial_ai_system.db`: A database file (likely an SQLite DB for the application).
- `requirements.txt`: Python requirements for backend (note: there's another `data/requirements.txt` under `backend/data` — may be duplicated or used for a different stage).
- `sqlite.db`: Another SQLite DB file used by the app (historical or runtime DB).

### `backend/debug_cad.py`
- Utility script for debugging CAD file handling (quick checks, local runs).

### `backend/scripts/` (utility scripts)
- `build_yolo_dataset.py`: Script to create YOLO datasets from CAD renders/annotations.
- `check_cad_db.py`: Script to validate entries in the CAD DB or check consistency.
- `cleanup_cad.py`: Clean-up utilities for CAD cache or temporary files.
- `dump_cad.py`: Export CAD DB or CAD content to files for debugging.
- `generate_mass_data.py`: Bulk data generation orchestration (synthetic images/labels).
- `live_detection.py`: Script to run detection on a live camera feed (CLI or testing tool).
- `query_db.py`: Quick query helpers to inspect the database contents.
- `query_logs.py`: Query and summarize logs for analysis.
- `seed_cad.py`: Seed CAD entries into the DB (sample dataset loader).
- `seed_users.py`: Seed initial user accounts into DB for testing.
- `train_yolo.py`: Script to train YOLO models with prepared datasets.
- `update_db.py`: Schema or content updates to the DB.

### `backend/synthetic_data/`
Contains synthetic images, labels and defects used for training and testing.
- `dataset/dataset.yaml`: Dataset manifest (likely for YOLO or augmentation pipeline).
- `dataset/images/...`: Rendered/training images (many PNGs for different parts and defect types).
- `dataset/labels/...`: Corresponding label TXT files for detections (YOLO format).
- `defects/`: Small set of defect overlay images used to generate synthetic defects.
- `images/`: Base rendered images for parts used in synthetic dataset creation.

### `backend/uploads/`
- Various uploaded CAD/model files (STL/STEP) used as test inputs or examples.

### DB files at backend root
- `vision_guard.db`, `vision_inspect.db`: Additional databases storing inspection records or user data.

## `frontend/`
Frontend application (likely built with Vite + React).
- `.gitignore`: Ignore file for frontend-specific artifacts.
- `README.md`: Frontend-specific README and run instructions.
- `eslint.config.js`: ESLint configuration for frontend linting.
- `index.html`: Frontend HTML entry template.
- `package.json` / `package-lock.json`: Frontend dependencies and scripts.
- `vite.config.js`: Vite bundler configuration.

### `frontend/public/`
- `favicon.svg`, `icons.svg`: Public assets (icons and favicons).

### `frontend/src/`
React source files:
- `App.jsx`: Main React application component.
- `main.jsx`: Frontend entrypoint (mounts React app and connects router/store).

#### `frontend/src/components/`
- `DashboardCard.jsx`: UI card used on dashboards.
- `HiddenAdminMenu.jsx`: Admin-only UI element for privileged actions.
- `Navbar.jsx`: Top navigation bar component.
- `ProtectedRoute.jsx`: Route guard component that checks authentication.
- `Sidebar.jsx`: Side navigation panel.
- `UploadBox.jsx`: Component to upload CAD files or assets.

#### `frontend/src/pages/`
Pages used in the single-page app:
- `AdminDashboard.jsx`, `ManagerDashboard.jsx`, `OperatorDashboard.jsx`: Role-specific dashboards.
- `AdminLogin.jsx`, `Login.jsx`: Login pages for admin and general users.
- `Analysis.jsx`: Page showing analysis results and visualizations.
- `DownloadLogs.jsx`: UI to download logs and reports.
- `FeatureEnhancement.jsx`: Possibly a feature-request or enhancement page.
- `LiveInspection.jsx`: Live inspection UI to see camera feed and detections.
- `LogManagement.jsx`: Page to manage and view logs.
- `ModeSelection.jsx`: Choose modes for inspection or operation.
- `ModelManagement.jsx`: Upload/manage ML models.
- `SettingsPage.jsx`: App settings UI (tolerances, thresholds etc.).
- `ToleranceSettings.jsx`: Specific page for tolerance configuration.
- `UploadDXF.jsx`: Page/component to upload DXF or CAD files.

#### `frontend/src/services/`
- `api.js`: Frontend HTTP client helpers and endpoints (axios/fetch wrappers).

#### `frontend/src/styles/`
- `dashboard.css`, `global.css`, `login.css`, `sidebar.css`: CSS files for layout and component styles.

## `scripts/`
- `capture_test_frames.py`: Script to capture frames from camera(s) for testing or dataset curation.
- `detect_cameras.py`: Utility to enumerate and test connected cameras.

## Misc
- `frontend/package-lock.json`: Lockfile for frontend dependencies.

---

## Notes and next steps
- The descriptions above were inferred from file names and common patterns. For more precise per-file documentation I can:
  1. Extract docstrings/comments from each Python/JS file and add a short summary.
  2. Expand `FILE_DOCUMENTATION.md` with per-function descriptions for key modules.
  3. Generate a navigable Markdown table of contents and link each file to its path in the repo.

Would you like me to (choose one):
- Produce an expanded per-file summary by reading the top docstrings/comments automatically? (recommended)
- Generate a navigable TOC and link every file to the repo path (quick clickable reference)?
- Stop here — this high-level per-file/folder summary is sufficient?

