from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import datetime, timedelta
from pathlib import Path
from app.db.session import get_db
from app.models.all_models import Detection

router = APIRouter(prefix="/api/detections", tags=["detections"])

@router.get("")
def get_detections(
    status: str = Query(None),
    defect_type: str = Query(None),
    limit: int = Query(50),
    db: Session = Depends(get_db)
):
    query = db.query(Detection)
    
    if status:
        query = query.filter(Detection.status == status)
    if defect_type:
        query = query.filter(Detection.defect_type == defect_type)
        
    detections = query.order_by(Detection.timestamp.desc()).limit(limit).all()
    if status == "Defective":
        detections = [
            detection
            for detection in detections
            if not detection.image_path or Path(detection.image_path).exists()
        ]
    return detections

@router.get("/stats")
def get_stats(db: Session = Depends(get_db)):
    # 1. Total normal vs defective
    total_count = db.query(Detection).count()
    defective_count = db.query(Detection).filter(Detection.status == "Defective").count()
    normal_count = total_count - defective_count
    
    # 2. Defect count by type
    defect_groups = db.query(
        Detection.defect_type, 
        func.count(Detection.id)
    ).filter(Detection.status == "Defective").group_by(Detection.defect_type).all()
    
    defects_by_type = {t[0]: t[1] for t in defect_groups}
    
    # 3. Weekly over-time inspections (daily counts for last 7 days)
    today = datetime.utcnow().date()
    days_data = []
    for i in range(6, -1, -1):
        target_day = today - timedelta(days=i)
        start_dt = datetime(target_day.year, target_day.month, target_day.day)
        end_dt = start_dt + timedelta(days=1)
        
        day_total = db.query(Detection).filter(
            Detection.timestamp >= start_dt,
            Detection.timestamp < end_dt
        ).count()
        
        day_defective = db.query(Detection).filter(
            Detection.timestamp >= start_dt,
            Detection.timestamp < end_dt,
            Detection.status == "Defective"
        ).count()
        
        days_data.append({
            "date": target_day.strftime("%b %d"),
            "inspections": day_total,
            "defects": day_defective
        })
        
    # 4. Average confidence
    avg_confidence = db.query(func.avg(Detection.confidence)).scalar() or 0.0
    
    return {
        "total_inspections": total_count,
        "defective_count": defective_count,
        "normal_count": normal_count,
        "pass_rate": (normal_count / total_count * 100) if total_count > 0 else 100.0,
        "avg_confidence": float(avg_confidence),
        "defects_by_type": defects_by_type,
        "timeline": days_data
    }
