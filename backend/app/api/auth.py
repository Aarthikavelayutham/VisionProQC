import hashlib
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models.all_models import User
from app.services.logging_service import log_info, log_warning

router = APIRouter(prefix="/api/auth", tags=["auth"])

class LoginRequest(BaseModel):
    username: str
    password: str

@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    # Hash password
    pwd_hash = hashlib.sha256(payload.password.encode("utf-8")).hexdigest()
    
    # Query user
    user = db.query(User).filter(User.username == payload.username).first()
    
    if not user or user.password_hash != pwd_hash:
        log_warning(db, f"Failed login attempt for username: {payload.username}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password"
        )
        
    log_info(db, f"User {user.username} logged in successfully", user_role=user.role)
    
    return {
        "username": user.username,
        "role": user.role,
        "status": "success"
    }
