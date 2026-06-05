import os
import sys

# Add backend directory to sys.path so we can import app modules
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import app.models.all_models as models
import hashlib

# Database connection
engine = create_engine("postgresql+psycopg2://postgres:Abinaya%402005@localhost:5432/industrial_ai_db")
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
db = SessionLocal()

def create_default_users():
    users = [
        {"username": "Admin", "password": "password123", "role": "Admin"},
        {"username": "Manager", "password": "password123", "role": "Manager"},
        {"username": "Operator", "password": "password123", "role": "Operator"}
    ]
    
    for user_data in users:
        existing_user = db.query(models.User).filter(models.User.username == user_data["username"]).first()
        if not existing_user:
            hashed_password = hashlib.sha256(user_data["password"].encode("utf-8")).hexdigest()
            new_user = models.User(
                username=user_data["username"],
                password_hash=hashed_password,
                role=user_data["role"]
            )
            db.add(new_user)
            print(f"Created user: {user_data['username']}")
        else:
            print(f"User {user_data['username']} already exists.")
            
    db.commit()
    print("User initialization complete.")

if __name__ == "__main__":
    create_default_users()
