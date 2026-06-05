from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime
from datetime import datetime
from app.db.database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, nullable=False, index=True)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False) # Admin, Manager, Operator
    created_at = Column(DateTime, default=datetime.utcnow)

class Detection(Base):
    __tablename__ = "detections"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    defect_type = Column(String, nullable=False) # e.g. "scratch", "hole", "none"
    confidence = Column(Float, nullable=False)
    image_path = Column(String, nullable=True) # renders/snapshot_xxx.png
    bounding_box = Column(String, nullable=True) # JSON-serialized list of coords
    status = Column(String, nullable=False) # "Normal" or "Defective"

class ModelDB(Base):
    __tablename__ = "models"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False, unique=True)
    path = Column(String, nullable=False)
    is_active = Column(Boolean, default=False)
    uploaded_at = Column(DateTime, default=datetime.utcnow)

class LogEntry(Base):
    __tablename__ = "logs"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    level = Column(String, nullable=False) # INFO, WARNING, ERROR
    message = Column(String, nullable=False)
    user_role = Column(String, nullable=True)

class SystemSettings(Base):
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True, index=True)
    confidence_threshold = Column(Float, default=0.25)
    camera_index = Column(Integer, default=0)
    enable_alerts = Column(Boolean, default=True)
    alert_sound = Column(Boolean, default=True)
    alert_threshold = Column(Float, default=0.70)
    theme = Column(String, default="dark") # dark, light, cyberpunk
    mm_per_pixel = Column(Float, default=0.455)
    dimension_tolerance_mm = Column(Float, default=1.0)
    feature_tolerance_mm = Column(Float, default=1.0)
    contour_threshold = Column(Float, default=5.0)
