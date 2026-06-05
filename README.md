# VisionGuard AI

![VisionGuard AI](https://img.shields.io/badge/Status-Active-brightgreen) ![License](https://img.shields.io/badge/License-MIT-blue)

**VisionGuard AI** is a state-of-the-art Industrial AI Inspection System. It leverages real-time computer vision (OpenCV) and deep learning (YOLOv11) to automate quality control on manufacturing assembly lines, detecting defects and validating part dimensions against uploaded CAD (`.dxf`, `.step`, `.stp`, `.iges`, `.igs`, `.stl`) blueprints.

---

## 🚀 Key Features

- **Real-Time AI Inference:** Streams live camera feeds and applies YOLOv11 object detection to highlight defects with bounding boxes in real-time.
- **CAD Dimension Validation:** Upload CAD files (`.dxf`, `.step`, `.stp`, `.iges`, `.igs`, `.stl`) to parse expected dimensions and cross-reference them against real-world parts using mm/pixel calibration.
- **Role-Based Access Control:** Secure dashboards tailored for Admins, Managers, and Operators.
- **Analytics & Reporting:** Interactive charts to visualize defect trends and system performance over time.
- **Dynamic Model Management:** Hot-swap custom YOLO `.pt` models on the fly through the Admin UI.

---

## 🛠️ Technology Stack

**Frontend**
- React 19
- Vite
- TailwindCSS
- Chart.js

**Backend**
- Python 3
- FastAPI
- OpenCV (`cv2`)
- Ultralytics YOLOv11
- SQLAlchemy (SQLite)

---

## 📂 Project Structure

```text
VisionGuard_Ai/
├── backend/
│   ├── app/            # FastAPI application (routers, models, services)
│   ├── data/           # SQLite database and cache files
│   ├── renders/        # Saved snapshots of detected defects
│   ├── scripts/        # Utility scripts (seed database, test inference)
│   ├── .env            # Backend environment variables
│   └── requirements.txt
└── frontend/
    ├── src/            # React application source code
    ├── package.json    # Frontend dependencies
    └── vite.config.js
```

---

## ⚙️ Installation & Setup

### Prerequisites
- Python 3.9+
- Node.js 18+

### 1. Backend Setup

Navigate to the `backend` directory:
```bash
cd backend
```

Create a virtual environment and install dependencies:
```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

Ensure your `.env` file is set up correctly (pointing to the `data/` directory):
```env
DATABASE_URL=sqlite:///./data/industrial_ai_system.db
```

Start the FastAPI server:
```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
*The backend will be available at `http://localhost:8000`. API documentation is at `http://localhost:8000/docs`.*

### 2. Frontend Setup

Open a new terminal and navigate to the `frontend` directory:
```bash
cd frontend
```

Install dependencies:
```bash
npm install
```

Start the Vite development server:
```bash
npm run dev
```
*The frontend will be available at `http://localhost:5173`.*

---

## 👥 Default Users (For Testing)

If you have seeded the database using `backend/scripts/seed_users.py`, you can log in with the following default credentials:
- **Admin:** `admin` / `admin`
- **Manager:** `manager` / `manager`
- **Operator:** `operator` / `operator`

---

## 📄 License
This project is licensed under the MIT License.
