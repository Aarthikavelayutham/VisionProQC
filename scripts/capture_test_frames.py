import cv2
import os

def capture_frames():
    os.makedirs("renders", exist_ok=True)
    for idx in [0, 1, 2]:
        cap = cv2.VideoCapture(idx)
        if cap.isOpened():
            # read 10 frames to warm up
            for _ in range(10):
                cap.read()
            ret, frame = cap.read()
            if ret and frame is not None:
                path = f"renders/test_cam_{idx}.jpg"
                cv2.imwrite(path, frame)
                print(f"Captured index {idx} to {path}, shape: {frame.shape}")
            else:
                print(f"Failed to read frame from index {idx}")
            cap.release()
        else:
            print(f"Index {idx} failed to open")

if __name__ == "__main__":
    capture_frames()
