from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os

from app.api.cad_upload import router as cad_router
from app.api.inference_api import router as inference_router
from app.api.live_stream import router as live_router
from app.api.auth import router as auth_router
from app.api.settings import router as settings_router
from app.api.detections import router as detections_router
from app.api.models_api import router as models_router
from app.api.logs_api import router as logs_router
from app.api.reports import router as reports_router

from app.db.database import Base, engine, run_lightweight_migrations
import app.models.all_models  # Import all models to register them
from app.models.cad_file import CADFile
from app.db.init_db import init_database

# Automatically create all tables if they don't exist
Base.metadata.create_all(bind=engine)
run_lightweight_migrations()
init_database()

# Ensure renders folder exists
os.makedirs("renders", exist_ok=True)

app = FastAPI(
    title="Industrial AI Inspection System",
    version="1.0.0"
)

# CORS MIDDLEWARE
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# STATIC RENDERS SERVING
app.mount("/renders", StaticFiles(directory="renders"), name="renders")

# ROUTES
app.include_router(auth_router)
app.include_router(cad_router)
app.include_router(inference_router)
app.include_router(live_router)
app.include_router(settings_router)
app.include_router(detections_router)
app.include_router(models_router)
app.include_router(logs_router)
app.include_router(reports_router)

@app.get("/")
def root():
    return {
        "message": "Industrial AI Backend Running",
        "status": "online"
    }
