import os
import shutil
import yaml
from pathlib import Path
from datetime import datetime
from typing import Optional

from app.db.session import SessionLocal
from app.models.all_models import ModelDB
from app.models.cad_file import CADFile
from app.services.logging_service import log_info, log_warning
from app.services.synthetic_generator import add_synthetic_defects
from app.services.yolo_formatter import create_yolo_label

os.environ.setdefault("YOLO_CONFIG_DIR", str(Path("runs/ultralytics_config").absolute()))

def run_auto_train_pipeline(raw_base_name: str, generated_images: list, cad_file_id: Optional[int] = None):
    """
    Background task to auto-train a YOLO model based on uploaded CAD renders.
    """
    db = SessionLocal()
    
    import re
    # Sanitize base_name to avoid Ultralytics pathing errors on Windows
    base_name = re.sub(r'[^a-zA-Z0-9_\-]', '_', raw_base_name)
    
    try:
        log_info(db, f"Auto-train pipeline started for CAD model: {base_name} (original: {raw_base_name})")
        cad_file = db.query(CADFile).filter(CADFile.id == cad_file_id).first() if cad_file_id else None
        if cad_file:
            cad_file.training_status = "training"
            cad_file.training_message = "Synthetic dataset generated. YOLO training is running."
            db.commit()

        # 1. Setup Dataset Directories
        dataset_dir = Path("synthetic_data/dataset")
        images_dir = dataset_dir / "images" / "train"
        labels_dir = dataset_dir / "labels" / "train"
        
        # Clean previous dataset if any
        if dataset_dir.exists():
            shutil.rmtree(dataset_dir)
            
        images_dir.mkdir(parents=True, exist_ok=True)
        labels_dir.mkdir(parents=True, exist_ok=True)

        # 2. Process synthetic images and generate defects
        # For a minimal training loop, we duplicate the views a few times
        log_info(db, "Generating synthetic defects for dataset...")
        
        augmented_images = []
        for img_path in generated_images:
            for i in range(10): # Create 10 augmented versions per view (40 total)
                defect_img_path, defect_labels = add_synthetic_defects(img_path)
                
                # Copy image to dataset directory
                dest_img_path = images_dir / f"{Path(defect_img_path).stem}_{i}.png"
                shutil.copy(defect_img_path, dest_img_path)
                
                # Generate YOLO label for this image
                # Standard width/height from synthetic_generator is 640x480
                label_path = create_yolo_label(
                    image_path=str(dest_img_path),
                    defect_labels=defect_labels,
                    image_width=640,
                    image_height=480
                )
                
                # Move label to dataset labels directory
                dest_label_path = labels_dir / Path(label_path).name
                shutil.move(label_path, dest_label_path)

        # 3. Create dataset.yaml
        yaml_path = dataset_dir / "dataset.yaml"
        dataset_config = {
            "path": str(dataset_dir.absolute()),
            "train": "images/train",
            "val": "images/train", # Using train as val for this minimal simulation
            "names": {
                0: "industrial_defect" # Flattening classes to a single defect class for simplicity
            }
        }
        with open(yaml_path, "w") as f:
            yaml.dump(dataset_config, f)

        # 4. Train YOLO Model
        log_info(db, f"Starting YOLO training for {base_name}. This may take a moment...")
        from ultralytics import YOLO
        model = YOLO("yolo11n.pt") # Base model
        
        # Train briefly by default so the desktop app remains usable on CPU.
        results = model.train(
            data=str(yaml_path),
            epochs=2,
            imgsz=640,
            project="runs",
            name=f"train_{base_name}",
            exist_ok=True
        )

        # 5. Move best weights and Register in Database
        # Ultralytics saves best model to some nested dir depending on environment.
        # We'll search for it safely.
        best_weights_path = None
        for p in Path("runs").rglob(f"train_{base_name}/weights/best.pt"):
            best_weights_path = p
            break
            
        if best_weights_path and best_weights_path.exists():
            # Clear session cache to see models added by parallel tasks
            db.commit()
            
            # Find a unique model name
            base_model_name = f"{base_name}_yolo"
            model_name = base_model_name
            counter = 1
            
            while db.query(ModelDB).filter(ModelDB.name == model_name).first():
                model_name = f"{base_model_name} {counter}"
                counter += 1
                
            # Create a unique file path for the weights
            unique_stem = f"{base_name}_{counter-1}" if counter > 1 else base_name
            final_model_path = Path("runs") / f"{unique_stem}_model.pt"
            
            shutil.copy(best_weights_path, final_model_path)
            
            # Deactivate all current models
            db.query(ModelDB).update({ModelDB.is_active: False})
            
            # Register new model and set as active
            new_model = ModelDB(
                name=model_name,
                path=str(final_model_path),
                is_active=True
            )
            db.add(new_model)
            db.flush()
            if cad_file:
                cad_file.model_id = new_model.id
                cad_file.training_status = "ready"
                cad_file.training_message = f"Trained synthetic YOLO model: {model_name}"
            new_model_name = new_model.name
                
            db.commit()
            
            log_info(db, f"Training complete! Custom model '{new_model_name}' is now active.")
        else:
            if cad_file:
                cad_file.training_status = "failed"
                cad_file.training_message = "Training finished but best.pt was not created."
                db.commit()
            log_warning(db, f"Training failed to output weights for {base_name}.")

    except Exception as e:
        db.rollback()
        try:
            cad_file = db.query(CADFile).filter(CADFile.id == cad_file_id).first() if cad_file_id else None
            if cad_file:
                cad_file.training_status = "failed"
                cad_file.training_message = str(e)
                db.commit()
        except Exception:
            db.rollback()
        print(f"Error in auto-train pipeline: {e}")
        try:
            log_warning(db, f"Auto-train pipeline failed: {str(e)}")
        except:
            pass
    finally:
        db.close()
