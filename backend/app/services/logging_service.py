from sqlalchemy.orm import Session
from app.models.all_models import LogEntry
from datetime import datetime

def log_event(db: Session, level: str, message: str, user_role: str = None):
    try:
        log_entry = LogEntry(
            timestamp=datetime.utcnow(),
            level=level,
            message=message,
            user_role=user_role
        )
        db.add(log_entry)
        db.commit()
        db.refresh(log_entry)
        return log_entry
    except Exception as e:
        print(f"Failed to log event: {e}")
        db.rollback()
        return None

def log_info(db: Session, message: str, user_role: str = None):
    return log_event(db, "INFO", message, user_role)

def log_warning(db: Session, message: str, user_role: str = None):
    return log_event(db, "WARNING", message, user_role)

def log_error(db: Session, message: str, user_role: str = None):
    return log_event(db, "ERROR", message, user_role)
