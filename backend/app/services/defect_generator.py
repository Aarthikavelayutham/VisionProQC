import cv2
import random
import numpy as np
from pathlib import Path


DEFECT_DIR = Path("synthetic_data/defects")
DEFECT_DIR.mkdir(parents=True, exist_ok=True)


def add_scratch(image):

    h, w = image.shape[:2]

    x1 = random.randint(0, w - 1)
    y1 = random.randint(0, h - 1)

    x2 = random.randint(0, w - 1)
    y2 = random.randint(0, h - 1)

    color = (0, 0, 0)

    thickness = random.randint(1, 3)

    cv2.line(
        image,
        (x1, y1),
        (x2, y2),
        color,
        thickness
    )

    return image


def add_hole(image):

    h, w = image.shape[:2]

    center = (
        random.randint(50, w - 50),
        random.randint(50, h - 50)
    )

    radius = random.randint(10, 30)

    cv2.circle(
        image,
        center,
        radius,
        (0, 0, 0),
        -1
    )

    return image


def generate_defect(image_path: str):

    image = cv2.imread(image_path)

    defect_type = random.choice([
        "scratch",
        "hole"
    ])

    if defect_type == "scratch":

        defective_image = add_scratch(image)

    else:

        defective_image = add_hole(image)

    output_path = DEFECT_DIR / (
        Path(image_path).stem + "_defect.png"
    )

    cv2.imwrite(
        str(output_path),
        defective_image
    )

    return {
        "defect_type": defect_type,
        "defect_image": str(output_path)
    }