from fastapi import APIRouter, UploadFile, File
from pathlib import Path
import shutil

from app.services.inference_service import (
    detect_defects
)


router = APIRouter()

UPLOAD_DIR = Path("inference_uploads")

UPLOAD_DIR.mkdir(
    exist_ok=True
)


@router.post("/detect-defects/")
async def detect_defect_api(

    file: UploadFile = File(...)
):

    file_path = (
        UPLOAD_DIR / file.filename
    )

    with open(file_path, "wb") as buffer:

        shutil.copyfileobj(
            file.file,
            buffer
        )

    detections = detect_defects(
        str(file_path)
    )

    return {

        "filename": file.filename,

        "detections": detections,

        "total_defects": len(detections)
    }