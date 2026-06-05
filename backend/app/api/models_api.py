import os
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, status
from sqlalchemy.orm import Session
from pathlib import Path
from app.db.session import get_db
from app.models.all_models import ModelDB
from app.services.logging_service import log_info, log_error

router = APIRouter(prefix="/api/models", tags=["models"])

MODELS_DIR = Path("runs/models")
MODELS_DIR.mkdir(parents=True, exist_ok=True)

@router.get("")
def list_models(db: Session = Depends(get_db)):
    return db.query(ModelDB).order_by(ModelDB.uploaded_at.desc()).all()

@router.post("/upload")
async def upload_model(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename.endswith(".pt"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only YOLO model weights (.pt files) are allowed."
        )
        
    model_name = file.filename
    # Check duplicate
    existing = db.query(ModelDB).filter(ModelDB.name == model_name).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Model with name {model_name} already exists."
        )
        
    file_path = MODELS_DIR / model_name
    try:
        with open(file_path, "wb") as buffer:
            import shutil
            shutil.copyfileobj(file.file, buffer)
            
        new_model = ModelDB(
            name=model_name,
            path=str(file_path),
            is_active=False
        )
        db.add(new_model)
        db.commit()
        db.refresh(new_model)
        
        log_info(db, f"Uploaded new YOLO model: {model_name}")
        return new_model
    except Exception as e:
        log_error(db, f"Failed to upload model: {e}")
        if file_path.exists():
            os.remove(file_path)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save model file: {e}"
        )

@router.put("/{model_id}/activate")
def activate_model(model_id: int, db: Session = Depends(get_db)):
    model = db.query(ModelDB).filter(ModelDB.id == model_id).first()
    if not model:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Model not found"
        )
        
    # Mark all models as inactive
    db.query(ModelDB).update({ModelDB.is_active: False})
    
    # Mark selected model as active
    model.is_active = True
    db.commit()
    db.refresh(model)
    
    # Force inference cache to reload
    from app.services import inference_service
    inference_service._cached_model = None
    inference_service._cached_model_path = None
    
    log_info(db, f"Activated model: {model.name}")
    return model

@router.delete("/{model_id}")
def delete_model(model_id: int, db: Session = Depends(get_db)):
    model = db.query(ModelDB).filter(ModelDB.id == model_id).first()
    if not model:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Model not found"
        )
        
    if model.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete the currently active model."
        )
        
    try:
        # Delete file from disk
        if os.path.exists(model.path) and "yolo11n.pt" not in model.path:
            os.remove(model.path)
            
        db.delete(model)
        db.commit()
        
        log_info(db, f"Deleted model record: {model.name}")
        return {"status": "success", "message": f"Model {model.name} deleted successfully."}
    except Exception as e:
        log_error(db, f"Failed to delete model: {e}")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete model: {e}"
        )
