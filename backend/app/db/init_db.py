import hashlib
from app.db.database import engine, Base
from app.db.session import SessionLocal

# Import models to register them with Base
from app.models.cad_file import CADFile
from app.models.all_models import User, Detection, ModelDB, LogEntry, SystemSettings

def get_sha256(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()

def init_database():
    # Create all tables in SQLite
    Base.metadata.create_all(bind=engine)
    print("Database tables created successfully")

    db = SessionLocal()
    try:
        # 1. Seed Default Users
        default_users = [
            {"username": "admin", "password": "admin123", "role": "Admin"},
            {"username": "manager", "password": "manager123", "role": "Manager"},
            {"username": "operator", "password": "operator123", "role": "Operator"}
        ]

        for user_data in default_users:
            existing_user = db.query(User).filter(User.username == user_data["username"]).first()
            if not existing_user:
                new_user = User(
                    username=user_data["username"],
                    password_hash=get_sha256(user_data["password"]),
                    role=user_data["role"]
                )
                db.add(new_user)
                print(f"Seeded user: {user_data['username']} ({user_data['role']})")

        # 2. Seed Default Settings
        settings_record = db.query(SystemSettings).first()
        if not settings_record:
            default_settings = SystemSettings(
                confidence_threshold=0.25,
                camera_index=0,
                enable_alerts=True,
                alert_sound=True,
                alert_threshold=0.70,
                theme="dark"
            )
            db.add(default_settings)
            print("Seeded default system settings")

        # 3. Seed Default YOLO Model Record
        yolo_model = db.query(ModelDB).filter(ModelDB.name == "YOLO11n Default").first()
        if not yolo_model:
            default_model = ModelDB(
                name="YOLO11n Default",
                path="yolo11n.pt",
                is_active=True
            )
            db.add(default_model)
            print("Seeded default YOLO model record")

        db.commit()
        print("Database seeding completed.")
    except Exception as e:
        db.rollback()
        print(f"Error during seeding: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    init_database()