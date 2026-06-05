import cv2
from ultralytics import YOLO


model = YOLO(
    "runs/detect/industrial_defect_model/weights/best.pt"
)


cap = cv2.VideoCapture(0)


while True:

    ret, frame = cap.read()

    if not ret:
        break

    results = model.predict(
        source=frame,
        conf=0.25,
        verbose=False
    )

    annotated_frame = results[0].plot()

    cv2.imshow(
        "Industrial Defect Detection",
        annotated_frame
    )

    key = cv2.waitKey(1)

    if key == ord("q"):
        break


cap.release()

cv2.destroyAllWindows()