import csv
import io
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models.all_models import LogEntry

router = APIRouter(prefix="/api/logs", tags=["logs"])

@router.get("")
def get_logs(limit: int = 100, db: Session = Depends(get_db)):
    return db.query(LogEntry).order_by(LogEntry.timestamp.desc()).limit(limit).all()

@router.get("/export")
def export_logs(db: Session = Depends(get_db)):
    logs = db.query(LogEntry).order_by(LogEntry.timestamp.desc()).all()
    
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Timestamp", "Level", "Message", "User Role"])
    
    for log in logs:
        writer.writerow([
            log.id,
            log.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            log.level,
            log.message,
            log.user_role or "System"
        ])
        
    output.seek(0)
    
    headers = {
        'Content-Disposition': 'attachment; filename="system_logs.csv"'
    }
    
    return StreamingResponse(
        iter([output.getvalue()]), 
        media_type="text/csv", 
        headers=headers
    )
