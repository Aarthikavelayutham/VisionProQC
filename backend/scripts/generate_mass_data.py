import cv2
import random
from pathlib import Path

from app.services.synthetic_generator import (
    add_synthetic_defects
)


SOURCE_IMAGES = Path("synthetic_data/images")

AUGMENTED_OUTPUT = Path(
    "synthetic_data/mass_generated"
)

AUGMENTED_OUTPUT.mkdir(
    parents=True,
    exist_ok=True
)


image_files = list(
    SOURCE_IMAGES.glob("*.png")
)


TARGET_PER_IMAGE = 50


for image_path in image_files:

    for i in range(TARGET_PER_IMAGE):

        defect_image_path, labels = (
            add_synthetic_defects(
                str(image_path)
            )
        )

        image = cv2.imread(defect_image_path)

        if image is None:
            continue

        if random.random() > 0.5:

            image = cv2.flip(image, 1)

        if random.random() > 0.5:

            image = cv2.GaussianBlur(
                image,
                (5, 5),
                0
            )

        brightness = random.randint(-40, 40)

        image = cv2.convertScaleAbs(
            image,
            alpha=1,
            beta=brightness
        )

        output_name = (
            f"{image_path.stem}_{i}.png"
        )

        output_path = (
            AUGMENTED_OUTPUT / output_name
        )

        cv2.imwrite(
            str(output_path),
            image
        )

print("Mass synthetic dataset generated")