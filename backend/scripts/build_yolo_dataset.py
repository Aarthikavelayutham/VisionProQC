import cv2
import shutil
import random

from pathlib import Path

from app.services.synthetic_generator import (
    add_synthetic_defects
)

from app.services.yolo_formatter import (
    create_yolo_label
)


IMAGES_DIR = Path("synthetic_data/mass_generated")
LABELS_DIR = Path("synthetic_data/labels")

YOLO_IMAGES_TRAIN = Path("yolo_dataset/images/train")
YOLO_IMAGES_VAL = Path("yolo_dataset/images/val")

YOLO_LABELS_TRAIN = Path("yolo_dataset/labels/train")
YOLO_LABELS_VAL = Path("yolo_dataset/labels/val")


YOLO_IMAGES_TRAIN.mkdir(parents=True, exist_ok=True)
YOLO_IMAGES_VAL.mkdir(parents=True, exist_ok=True)

YOLO_LABELS_TRAIN.mkdir(parents=True, exist_ok=True)
YOLO_LABELS_VAL.mkdir(parents=True, exist_ok=True)


image_files = list(IMAGES_DIR.glob("*.png"))

random.shuffle(image_files)

split_index = int(len(image_files) * 0.8)

train_files = image_files[:split_index]
val_files = image_files[split_index:]


def process_files(files, image_dest, label_dest):

    for image_path in files:

        defect_image_path, defect_labels = (
            add_synthetic_defects(str(image_path))
        )

        image = cv2.imread(defect_image_path)

        height, width = image.shape[:2]

        label_path = create_yolo_label(
            defect_image_path,
            defect_labels,
            width,
            height
        )

        shutil.copy(
            defect_image_path,
            image_dest / Path(defect_image_path).name
        )

        shutil.copy(
            label_path,
            label_dest / Path(label_path).name
        )


process_files(
    train_files,
    YOLO_IMAGES_TRAIN,
    YOLO_LABELS_TRAIN
)

process_files(
    val_files,
    YOLO_IMAGES_VAL,
    YOLO_LABELS_VAL
)


dataset_yaml = Path("yolo_dataset/dataset.yaml")

dataset_yaml.write_text(
"""
path: yolo_dataset

train: images/train
val: images/val

names:
  0: defect
"""
)

print({
    "train_images": len(train_files),
    "val_images": len(val_files)
})