from ultralytics import YOLO


model = YOLO("yolo11n.pt")


model.train(

    data="yolo_dataset/dataset.yaml",

    epochs=20,

    imgsz=640,

    batch=2,

    name="industrial_defect_model"
)