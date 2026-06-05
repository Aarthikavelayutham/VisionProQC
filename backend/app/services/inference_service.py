import os
from sqlalchemy.orm import Session
from app.db.session import SessionLocal
from app.models.all_models import ModelDB, SystemSettings

# Cache variables to avoid loading model on every frame
_cached_model = None
_cached_model_path = None
os.environ.setdefault("YOLO_CONFIG_DIR", os.path.abspath("runs/ultralytics_config"))

def get_active_model(db: Session = None):
    global _cached_model, _cached_model_path
    
    close_db = False
    if db is None:
        db = SessionLocal()
        close_db = True
        
    model_path = "yolo11n.pt" # Default fallback
    
    try:
        active_model_rec = db.query(ModelDB).filter(ModelDB.is_active == True).first()
        if active_model_rec and os.path.exists(active_model_rec.path):
            model_path = active_model_rec.path
            engine_path = model_path.replace('.pt', '.engine')
            if os.path.exists(engine_path):
                model_path = engine_path
        else:
            # Look for any custom best.engine or best.pt weights
            import glob
            engines = glob.glob("runs/detect/*/weights/best.engine")
            weights = glob.glob("runs/detect/*/weights/best.pt")
            if engines:
                model_path = sorted(engines)[-1]
            elif weights:
                model_path = sorted(weights)[-1]
            elif os.path.exists("yolo11n.engine"):
                model_path = "yolo11n.engine"
    except Exception as e:
        print(f"Error fetching active model from DB: {e}")
    finally:
        if close_db:
            db.close()
            
    # Load and cache
    if _cached_model is None or _cached_model_path != model_path:
        try:
            from ultralytics import YOLO
            print(f"Loading YOLO model weights: {model_path}")
            _cached_model = YOLO(model_path)
            _cached_model_path = model_path
        except Exception as e:
            from ultralytics import YOLO
            print(f"Error loading model {model_path}: {e}. Falling back to default yolo11n.pt")
            _cached_model = YOLO("yolo11n.pt")
            _cached_model_path = "yolo11n.pt"
            
    return _cached_model


def detect_defects(image_path: str, db: Session = None):
    # Retrieve active model
    yolo_model = get_active_model(db)
    
    # Retrieve system settings for threshold
    close_db = False
    if db is None:
        db = SessionLocal()
        close_db = True
        
    conf_threshold = 0.25
    try:
        settings_rec = db.query(SystemSettings).first()
        if settings_rec:
            conf_threshold = settings_rec.confidence_threshold
    except Exception as e:
        print(f"Error reading confidence threshold: {e}")
    finally:
        if close_db:
            db.close()

    # Predict
    results = yolo_model.predict(
        source=image_path,
        conf=conf_threshold,
        iou=0.45,
        agnostic_nms=True,
        verbose=False
    )

    detections = []
    for result in results:
        boxes = result.boxes
        for box in boxes:
            x1, y1, x2, y2 = box.xyxy[0].tolist()
            confidence = float(box.conf[0])
            class_id = int(box.cls[0])
            class_name = yolo_model.names.get(class_id, f"defect_{class_id}")

            detections.append({
                "class_id": class_id,
                "class_name": class_name,
                "confidence": confidence,
                "bounding_box": [x1, y1, x2, y2]
            })

    return detections
