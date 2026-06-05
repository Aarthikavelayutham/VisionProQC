from sqlalchemy import Column, Integer, String, DateTime, Float, Boolean
from datetime import datetime

from app.db.database import Base


class CADFile(Base):

    __tablename__ = "cad_files"

    id = Column(Integer, primary_key=True, index=True)

    filename = Column(String, nullable=False)

    file_path = Column(String, nullable=False)

    file_type = Column(String, nullable=False)
    product_model_name = Column(String, nullable=True)
    upload_index = Column(Integer, nullable=True)
    training_status = Column(String, default="not_started")
    training_message = Column(String, nullable=True)
    
    width = Column(Float, nullable=True)
    height = Column(Float, nullable=True)
    depth = Column(Float, nullable=True)
    is_active = Column(Boolean, default=False)
    model_id = Column(Integer, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
