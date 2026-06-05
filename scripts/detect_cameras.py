import cv2
import time

def test_cameras():
    print("Testing OpenCV VideoCapture indices...")
    for idx in range(6):
        cap = cv2.VideoCapture(idx)
        opened = cap.isOpened()
        print(f"Index {idx}: opened = {opened}")
        if opened:
            # try to read a few frames to see if it delivers frames
            frames_read = 0
            start_time = time.time()
            success = False
            for i in range(10):
                ret, frame = cap.read()
                if ret and frame is not None:
                    frames_read += 1
                    success = True
                time.sleep(0.05)
            print(f"  -> Read {frames_read}/10 frames successfully. Frame shape: {frame.shape if success else 'N/A'}")
            cap.release()

if __name__ == "__main__":
    test_cameras()
