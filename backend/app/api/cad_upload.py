from fastapi import APIRouter, UploadFile, File, Depends, BackgroundTasks
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

import shutil
from pathlib import Path

from app.db.session import get_db
from app.models.cad_file import CADFile
from app.models.all_models import ModelDB

from app.services.geometry_service import extract_geometry
from app.services.cad_metrology import cad_reference_specs
from app.services.render_service import render_iges_preview
from app.services.synthetic_generator import generate_multi_view_renders
from app.services.auto_train_service import run_auto_train_pipeline


router = APIRouter(prefix="/api", tags=["cad"])

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

ALLOWED_EXTENSIONS = [".step", ".stp", ".iges", ".igs", ".stl", ".dxf"]


def _safe_upload_path(original_filename: str, db: Session) -> Path:
    original_path = Path(original_filename)
    suffix = original_path.suffix.lower()
    stem = original_path.stem
    upload_number = db.query(CADFile).filter(CADFile.filename == original_filename).count() + 1

    if upload_number == 1:
        candidate = UPLOAD_DIR / original_filename
    else:
        candidate = UPLOAD_DIR / f"{stem}__upload_{upload_number:03d}{suffix}"

    while candidate.exists():
        upload_number += 1
        candidate = UPLOAD_DIR / f"{stem}__upload_{upload_number:03d}{suffix}"

    return candidate


def _cad_upload_index(original_filename: str, db: Session) -> int:
    return db.query(CADFile).filter(CADFile.filename == original_filename).count() + 1


def _cad_model_name(original_filename: str, upload_index: int) -> str:
    stem = Path(original_filename).stem
    safe_stem = "".join(ch.lower() if ch.isalnum() else "_" for ch in stem).strip("_")
    while "__" in safe_stem:
        safe_stem = safe_stem.replace("__", "_")
    safe_stem = safe_stem or "cad_model"
    return f"{safe_stem}_upload_{upload_index:03d}"


def _activate_model_for_cad(db: Session, cad_file: CADFile):
    if not cad_file.model_id:
        return None

    model = db.query(ModelDB).filter(ModelDB.id == cad_file.model_id).first()
    if not model:
        cad_file.model_id = None
        return None

    db.query(ModelDB).update({ModelDB.is_active: False})
    model.is_active = True

    from app.services import inference_service
    inference_service._cached_model = None
    inference_service._cached_model_path = None

    return model


def _cad_file_payload(cad_file: CADFile) -> dict:
    payload = {
        "id": cad_file.id,
        "filename": cad_file.filename,
        "file_path": cad_file.file_path,
        "file_type": cad_file.file_type,
        "product_model_name": cad_file.product_model_name,
        "upload_index": cad_file.upload_index,
        "training_status": cad_file.training_status,
        "training_message": cad_file.training_message,
        "width": cad_file.width,
        "height": cad_file.height,
        "depth": cad_file.depth,
        "is_active": cad_file.is_active,
        "model_id": cad_file.model_id,
        "created_at": cad_file.created_at,
        "cad_reference": {
            "features": [],
            "feature_count": 0,
            "specs": [],
        },
    }
    try:
        payload["cad_reference"] = cad_reference_specs(cad_file.file_path)
    except Exception as exc:
        payload["cad_reference"] = {
            "error": str(exc),
            "features": [],
            "feature_count": 0,
            "specs": [],
        }
    return payload


@router.post("/upload-cad/")
async def upload_cad_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):

    file_extension = Path(file.filename).suffix.lower()

    if file_extension not in ALLOWED_EXTENSIONS:

        return {
            "error": "Unsupported CAD file format"
        }

    upload_index = _cad_upload_index(file.filename, db)
    product_model_name = _cad_model_name(file.filename, upload_index)
    file_path = _safe_upload_path(file.filename, db)

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    geometry_data = extract_geometry(str(file_path))
    reference_data = {}
    try:
        reference_data = cad_reference_specs(str(file_path))
    except Exception as exc:
        reference_data = {
            "error": str(exc),
            "features": [],
            "feature_count": 0,
        }

    render_data = {}
    synthetic_data = {"generated_views": []}

    if file_extension in [".step", ".stp", ".iges", ".igs"]:
        render_data = render_iges_preview(str(file_path))
        synthetic_data = generate_multi_view_renders(
            str(file_path)
        )
    elif file_extension == ".stl":
        synthetic_data = generate_multi_view_renders(
            str(file_path)
        )

    db.query(CADFile).update({CADFile.is_active: False})

    cad_file = CADFile(
        filename=file.filename,
        file_path=str(file_path),
        file_type=file_extension,
        product_model_name=product_model_name,
        upload_index=upload_index,
        width=geometry_data.get("width"),
        height=geometry_data.get("height"),
        depth=geometry_data.get("depth"),
        is_active=True,
        training_status="queued" if synthetic_data["generated_views"] else "not_started",
        training_message=(
            "Synthetic views generated. YOLO training is queued."
            if synthetic_data["generated_views"]
            else "No synthetic training views were generated for this CAD file."
        ),
    )

    db.add(cad_file)

    db.commit()

    db.refresh(cad_file)

    # Queue background auto-training when render views exist. DXF is a 2D
    # metrology reference, so it does not produce multi-view YOLO training data.
    if synthetic_data["generated_views"]:
        background_tasks.add_task(
            run_auto_train_pipeline,
            raw_base_name=product_model_name,
            generated_images=synthetic_data["generated_views"],
            cad_file_id=cad_file.id,
        )

    return {
        "message": "CAD file uploaded successfully.",
        "file_id": cad_file.id,
        "filename": file.filename,
        "saved_path": str(file_path),
        "stored_as": file_path.name,
        "upload_index": upload_index,
        "product_model_name": product_model_name,
        "upload_order": cad_file.id,
        "geometry": geometry_data,
        "cad_reference": reference_data,
        "render": render_data,
        "synthetic_dataset": synthetic_data
    }

@router.get("/cad-files/")
def get_cad_files(db: Session = Depends(get_db)):
    """Fetch history of all uploaded CAD files."""
    return db.query(CADFile).order_by(CADFile.is_active.desc(), CADFile.created_at.desc()).all()


@router.get("/cad-files/active")
def get_active_cad_file(db: Session = Depends(get_db)):
    active = db.query(CADFile).filter(CADFile.is_active == True).first()
    if active:
        return _cad_file_payload(active)
    latest = db.query(CADFile).order_by(CADFile.created_at.desc()).first()
    if latest:
        latest.is_active = True
        db.commit()
        db.refresh(latest)
        return _cad_file_payload(latest)
    return JSONResponse({"error": "No CAD files uploaded."}, status_code=404)


@router.put("/cad-files/{cad_id}/activate")
def activate_cad_file(cad_id: int, db: Session = Depends(get_db)):
    cad_file = db.query(CADFile).filter(CADFile.id == cad_id).first()
    if not cad_file:
        return JSONResponse({"error": "CAD file not found."}, status_code=404)

    db.query(CADFile).update({CADFile.is_active: False})
    cad_file.is_active = True
    active_model = _activate_model_for_cad(db, cad_file)
    db.commit()
    db.refresh(cad_file)
    if active_model:
        db.refresh(active_model)
    return {
        "message": (
            f"Active product changed to {cad_file.filename} with model {active_model.name}."
            if active_model
            else f"Active CAD reference changed to {cad_file.filename}. No paired AI model is assigned yet."
        ),
        "cad_file": _cad_file_payload(cad_file),
        "active_model": active_model,
    }


@router.put("/cad-files/{cad_id}/model/{model_id}")
def assign_model_to_cad(cad_id: int, model_id: int, db: Session = Depends(get_db)):
    cad_file = db.query(CADFile).filter(CADFile.id == cad_id).first()
    if not cad_file:
        return JSONResponse({"error": "CAD file not found."}, status_code=404)

    model = db.query(ModelDB).filter(ModelDB.id == model_id).first()
    if not model:
        return JSONResponse({"error": "Model not found."}, status_code=404)

    cad_file.model_id = model.id
    if cad_file.is_active:
        _activate_model_for_cad(db, cad_file)

    db.commit()
    db.refresh(cad_file)
    db.refresh(model)

    return {
        "message": f"Paired {model.name} with {cad_file.filename}.",
        "cad_file": cad_file,
        "model": model,
    }


@router.delete("/cad-files/{cad_id}/model")
def clear_model_from_cad(cad_id: int, db: Session = Depends(get_db)):
    cad_file = db.query(CADFile).filter(CADFile.id == cad_id).first()
    if not cad_file:
        return JSONResponse({"error": "CAD file not found."}, status_code=404)

    cad_file.model_id = None
    db.commit()
    db.refresh(cad_file)
    return {
        "message": f"Removed paired AI model from {cad_file.filename}.",
        "cad_file": cad_file,
    }


@router.delete("/cad-files/{cad_id}")
def delete_cad_file(cad_id: int, db: Session = Depends(get_db)):
    import os
    cad_file = db.query(CADFile).filter(CADFile.id == cad_id).first()
    if not cad_file:
        return JSONResponse({"error": "CAD file not found."}, status_code=404)

    was_active = cad_file.is_active

    # Delete physical file
    if cad_file.file_path and os.path.exists(cad_file.file_path):
        try:
            os.remove(cad_file.file_path)
        except Exception:
            pass
            
    # Delete profile JSON if exists
    if cad_file.file_path:
        profile_path = cad_file.file_path.replace(Path(cad_file.file_path).suffix, "_profile.json")
        if os.path.exists(profile_path):
            try:
                os.remove(profile_path)
            except Exception:
                pass

    db.delete(cad_file)
    db.commit()

    if was_active:
        latest = db.query(CADFile).order_by(CADFile.created_at.desc()).first()
        if latest:
            latest.is_active = True
            db.commit()

    return {"message": f"Deleted CAD file {cad_file.filename}."}
