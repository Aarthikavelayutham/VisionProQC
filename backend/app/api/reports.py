from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
import os
from app.db.session import get_db
from app.services.report_generator import generate_pdf_report, generate_csv_report, get_daily_summary
from app.services.logging_service import log_info, log_error

router = APIRouter(prefix="/api/reports", tags=["reports"])

@router.get("/pdf")
def download_pdf_report(db: Session = Depends(get_db)):
    try:
        pdf_path = generate_pdf_report(db)
        if os.path.exists(pdf_path):
            log_info(db, f"PDF report downloaded: {os.path.basename(pdf_path)}")
            return FileResponse(
                path=pdf_path, 
                media_type="application/pdf", 
                filename=os.path.basename(pdf_path)
            )
        else:
            raise HTTPException(status_code=500, detail="Generated PDF report file not found")
    except Exception as e:
        log_error(db, f"Error generating PDF report: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/csv")
def download_csv_report(db: Session = Depends(get_db)):
    try:
        csv_path = generate_csv_report(db)
        if os.path.exists(csv_path):
            log_info(db, f"CSV report downloaded: {os.path.basename(csv_path)}")
            return FileResponse(
                path=csv_path, 
                media_type="text/csv", 
                filename=os.path.basename(csv_path)
            )
        else:
            raise HTTPException(status_code=500, detail="Generated CSV report file not found")
    except Exception as e:
        log_error(db, f"Error generating CSV report: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/summary")
def get_report_summary(db: Session = Depends(get_db)):
    return get_daily_summary(db)
