from pathlib import Path


LABELS_DIR = Path("synthetic_data/labels")
LABELS_DIR.mkdir(parents=True, exist_ok=True)


def create_yolo_label(

    image_path: str,

    defect_labels,

    image_width,

    image_height
):

    label_file = LABELS_DIR / (
        Path(image_path).stem + ".txt"
    )

    with open(label_file, "w") as f:

        for defect in defect_labels:

            x1, y1, x2, y2 = defect

            x_center = ((x1 + x2) / 2) / image_width
            y_center = ((y1 + y2) / 2) / image_height

            width = (x2 - x1) / image_width
            height = (y2 - y1) / image_height

            class_id = 0

            f.write(
                f"{class_id} "
                f"{x_center} "
                f"{y_center} "
                f"{width} "
                f"{height}\n"
            )

    return str(label_file)