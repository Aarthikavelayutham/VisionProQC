from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models.all_models import SystemSettings
from app.services.logging_service import log_info

router = APIRouter(prefix="/api/settings", tags=["settings"])

class SettingsUpdate(BaseModel):
    confidence_threshold: Optional[float] = None
    camera_index: Optional[int] = None
    enable_alerts: Optional[bool] = None
    alert_sound: Optional[bool] = None
    alert_threshold: Optional[float] = None
    theme: Optional[str] = None
    mm_per_pixel: Optional[float] = None
    dimension_tolerance_mm: Optional[float] = None
    feature_tolerance_mm: Optional[float] = None
    contour_threshold: Optional[float] = None

@router.get("")
def get_settings(db: Session = Depends(get_db)):
    settings = db.query(SystemSettings).first()
    if not settings:
        # Fallback creation if seeded settings are missing
        settings = SystemSettings(
            confidence_threshold=0.25,
            camera_index=0,
            enable_alerts=True,
            alert_sound=True,
            alert_threshold=0.70,
            theme="dark",
            mm_per_pixel=0.455,
            dimension_tolerance_mm=1.0,
            feature_tolerance_mm=1.0,
            contour_threshold=0.30,
        )
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings

@router.put("")
def update_settings(payload: SettingsUpdate, db: Session = Depends(get_db)):
    settings = db.query(SystemSettings).first()
    if not settings:
        settings = SystemSettings()
        db.add(settings)
        
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(settings, field, value)
    
    db.commit()
    db.refresh(settings)
    
    log_info(db, f"Updated system settings: Threshold={settings.confidence_threshold}, Alert Sound={settings.alert_sound}")
    return settings
