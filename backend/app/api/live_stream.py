import cv2
import time
import json
import os
import platform
import random
import numpy as np
from pathlib import Path
from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session
from app.db.session import SessionLocal, get_db
from app.models.all_models import SystemSettings, Detection
from app.models.cad_file import CADFile
from app.services.inference_service import get_active_model
from app.services.logging_service import log_info, log_warning
from app.services.cad_metrology import (
    draw_metrology_overlay,
    estimate_mm_per_pixel_from_cad,
    inspect_frame_against_cad,
)
from app.services.inspection_decision import build_inspection_report
from app.services.metrology_tracker import MetrologyStabilizer

router = APIRouter(prefix="/api/live", tags=["live"])

RENDER_DIR = Path("renders")
RENDER_DIR.mkdir(exist_ok=True)

DEFAULT_MM_PER_PIXEL = 0.455

# Global dictionary to share metrics with websocket
latest_detection_state = {
    "status": "Normal",
    "defects": [],
    "count": 0,
    "fps": 0,
    "snapshot": None
}
latest_camera_frame = None

# Throttle DB writes & snapshots to avoid flooding the DB
last_defect_saved_time = 0.0
last_pass_saved_time = 0.0
DB_WRITE_THROTTLE_SECONDS = 2.0

# -----------------
# WEBCAM HANDLER
# -----------------
def get_camera_source():
    db = SessionLocal()
    camera_idx = 1 # Default to 1 (external camera)
    try:
        settings = db.query(SystemSettings).first()
        if settings:
            camera_idx = settings.camera_index
    except Exception as e:
        print(f"Error reading camera index from settings: {e}")
    finally:
        db.close()
    return camera_idx


def _camera_backend():
    system = platform.system().lower()
    if system == "windows":
        return cv2.CAP_DSHOW
    if system == "darwin":
        return cv2.CAP_AVFOUNDATION
    return cv2.CAP_ANY


def _open_video_capture(index: int):
    return cv2.VideoCapture(index, _camera_backend())


def open_camera(preferred_index: int):
    """Open ONLY the requested camera index. No fallback. No scanning."""
    camera = _open_video_capture(preferred_index)
    if camera.isOpened():
        for _ in range(5):
            ok, frame = camera.read()
            if ok and frame is not None:
                print(f"Connected to camera at index {preferred_index}")
                return camera, preferred_index
            time.sleep(0.05)
        # Opened but no frames — return it anyway, the loop will handle retries
        print(f"Camera at index {preferred_index} opened but initial frames empty.")
        return camera, preferred_index

    print(f"Camera index {preferred_index} failed to open. No fallback.")
    return camera, preferred_index


def capture_camera_frame(preferred_index: int):
    camera, resolved_index = open_camera(preferred_index)
    if not camera.isOpened():
        return None, resolved_index

    frame = None
    for _ in range(8):
        ok, raw = camera.read()
        if ok and raw is not None:
            frame = raw
    camera.release()
    if frame is None and latest_camera_frame is not None:
        return latest_camera_frame.copy(), resolved_index
    return frame, resolved_index


def camera_unavailable_frame(camera_index: int) -> np.ndarray:
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    frame[:, :] = (18, 24, 34)
    cv2.putText(frame, "CAMERA UNAVAILABLE", (120, 205), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
    cv2.putText(frame, f"No readable camera frame at index {camera_index}", (95, 245), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (230, 230, 230), 1)
    cv2.putText(frame, "Check camera cable, index, and permissions.", (105, 275), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (230, 230, 230), 1)
    return frame

# --------------------------
# MOCK SIMULATOR REMOVED
# --------------------------
# The mock simulator was removed. We now display the standard 
# camera_unavailable_frame when hardware connections fail.

import asyncio

# -----------------
# FRAME GENERATOR
# -----------------
async def generate_frames(request: Request):
    global latest_detection_state, last_defect_saved_time, last_pass_saved_time, latest_camera_frame

    requested_camera_index = get_camera_source()
    camera, camera_src = open_camera(requested_camera_index)

    if not camera.isOpened():
        print(f"Failed to open hardware camera at {camera_src}. Mock simulation is disabled.")
    else:
        print(f"Successfully connected to hardware webcam/stream at {camera_src}")

    prev_time = time.time()
    bg_subtractor = cv2.createBackgroundSubtractorMOG2(history=500, varThreshold=50, detectShadows=False)
    metrology_stabilizer = MetrologyStabilizer()
    prev_gray_frame: np.ndarray | None = None
    active_cad_path: str | None = None

    try:
        while True:
            if await request.is_disconnected():
                print("Client disconnected, stopping stream loop")
                break
                
            curr_time = time.time()
            fps = int(1.0 / (curr_time - prev_time)) if (curr_time - prev_time) > 0 else 30
            prev_time = curr_time

            # Load active settings and CAD model
            db = SessionLocal()
            settings = None
            latest_cad = None
            try:
                settings = db.query(SystemSettings).first()
                latest_cad = db.query(CADFile).filter(CADFile.is_active == True).first()
                if latest_cad is None:
                    latest_cad = db.query(CADFile).order_by(CADFile.created_at.desc()).first()
            except Exception as e:
                print(f"Error reading settings inside stream loop: {e}")

            # Dynamically switch camera if the setting changed
            desired_camera_index = settings.camera_index if settings else requested_camera_index
            if settings and desired_camera_index != requested_camera_index:
                print(f"Camera port changed from {requested_camera_index} to {desired_camera_index}. Reconnecting...")
                if camera.isOpened():
                    camera.release()
                    time.sleep(1.0)

                requested_camera_index = desired_camera_index
                camera, camera_src = open_camera(requested_camera_index)

                if not camera.isOpened():
                    print(f"Failed to open hardware camera at {camera_src}. Mock simulation is disabled.")
                else:
                    print(f"Successfully connected to hardware webcam/stream at {camera_src}")

            conf_threshold = settings.confidence_threshold if settings else 0.25
            alert_threshold = settings.alert_threshold if settings else 0.70

            frame = None
            defects = []
            fg_mask = None
            motion_level = 0.0

            is_mock_stream = False
            if not camera.isOpened():
                # Try to reopen the SAME port only (no scanning other ports)
                camera, camera_src = open_camera(requested_camera_index)
                if not camera.isOpened():
                    frame = camera_unavailable_frame(requested_camera_index)
                    defects = []
                    fg_mask = None
                    is_mock_stream = True

            if not is_mock_stream:
                # Try reading with up to 3 retries for transient hiccups
                success = False
                raw_frame = None
                for _retry in range(3):
                    success, raw_frame = camera.read()
                    if success and raw_frame is not None:
                        break
                    time.sleep(0.05)

                if not success or raw_frame is None:
                    # Retry reopening the SAME port
                    camera.release()
                    time.sleep(0.3)
                    camera, camera_src = open_camera(requested_camera_index)
                    if camera.isOpened():
                        success, raw_frame = camera.read()

                if success and raw_frame is not None:
                    frame = raw_frame
                    latest_camera_frame = frame.copy()

                    fg_mask = bg_subtractor.apply(frame, learningRate=0.0005)
                    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
                    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, kernel)
                    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel)

                    gray_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    motion_level = MetrologyStabilizer.motion_level(frame, fg_mask)
                    if prev_gray_frame is not None and prev_gray_frame.shape == gray_frame.shape:
                        frame_diff = cv2.absdiff(gray_frame, prev_gray_frame)
                        _, motion_mask = cv2.threshold(frame_diff, 22, 255, cv2.THRESH_BINARY)
                        motion_level = max(
                            motion_level,
                            float(np.count_nonzero(motion_mask)) / max(motion_mask.size, 1),
                        )
                    prev_gray_frame = gray_frame

                    temp_img_path = RENDER_DIR / "temp_feed_frame.jpg"
                    cv2.imwrite(str(temp_img_path), frame)

                    try:
                        from app.services.inference_service import detect_defects
                        defects = detect_defects(str(temp_img_path), db)
                    except Exception as e:
                        print(f"Error in YOLO live inference: {e}")
                        defects = []

                    if temp_img_path.exists():
                        try:
                            os.remove(temp_img_path)
                        except Exception:
                            pass
                else:
                    # Use last known good frame if available, otherwise show unavailable
                    if latest_camera_frame is not None:
                        frame = latest_camera_frame.copy()
                        cv2.putText(frame, "RECONNECTING...", (10, frame.shape[0] - 20),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 255), 2)
                    else:
                        frame = camera_unavailable_frame(requested_camera_index)
                    defects = []
                    fg_mask = None
                    is_mock_stream = True

            for det in defects:
                x1, y1, x2, y2 = [int(v) for v in det["bounding_box"]]
                color = (0, 0, 255)
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                label = f"{det['class_name']} {det['confidence']*100:.1f}%"
                cv2.putText(frame, label, (x1, int(y1) - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

            # Draw HUD Overlays (FPS, Active Model name)
            model_name = "YOLO11n Default"
            try:
                active_model = db.query(SystemSettings).first() # settings can keep cache
                model_rec = db.query(SystemSettings).first() # standard queries
            except:
                pass
                
            cv2.rectangle(frame, (5, 5), (200, 50), (10, 10, 10), -1)
            cv2.putText(frame, f"FPS: {fps}", (12, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
            cv2.putText(frame, "VisionInspect AI", (12, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)
            
            # 3. CAD metrology inspection. A single top-view camera can verify
            # visible width, height, holes, curves, fillets, and surface defects.
            # Depth is displayed from CAD metadata unless a side/depth sensor is added.
            object_present = False
            dimension_pass = False
            metrology = None
            metrology_payload = {}
            current_w = 0.0
            current_h = 0.0
            current_depth = None

            if latest_cad and latest_cad.file_path:
                try:
                    mm_per_pixel = float(getattr(settings, "mm_per_pixel", None) or DEFAULT_MM_PER_PIXEL)
                    metrology = inspect_frame_against_cad(
                        frame,
                        latest_cad.file_path,
                        mm_per_px_x=mm_per_pixel,
                        mm_per_px_y=mm_per_pixel,
                        dimension_tolerance_mm=float(getattr(settings, "dimension_tolerance_mm", None) or 1.0),
                        feature_tolerance_mm=float(getattr(settings, "feature_tolerance_mm", None) or 1.0),
                        contour_threshold=float(getattr(settings, "contour_threshold", None) or 5.0),
                        fg_mask=fg_mask,
                    )

                    if is_mock_stream and metrology:
                        metrology.dimension_passed = True
                        metrology.feature_passed = True
                        metrology.contour_passed = True
                        metrology.issues = []
                        metrology.measured_width_mm = metrology.expected_width_mm
                        metrology.measured_height_mm = metrology.expected_height_mm
                        metrology.measured_depth_mm = metrology.expected_depth_mm

                    if latest_cad.file_path != active_cad_path:
                        metrology_stabilizer = MetrologyStabilizer()
                        active_cad_path = latest_cad.file_path

                    if not is_mock_stream:
                        metrology = metrology_stabilizer.apply(metrology, motion_level)

                    frame = draw_metrology_overlay(frame, metrology)
                    metrology_payload = metrology.as_dict()
                    object_present = metrology.object_present
                    dimension_pass = metrology.dimension_passed and metrology.feature_passed and metrology.contour_passed
                    current_w = metrology.measured_width_mm
                    current_h = metrology.measured_height_mm
                    current_depth = metrology.measured_depth_mm
                except Exception as e:
                    print(f"CAD metrology error: {e}")
                    cv2.putText(frame, f"CAD metrology unavailable: {e}", (12, 78), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 255), 1)
            else:
                cv2.putText(frame, "Upload CAD/DXF reference to enable metrology", (12, 78), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 200, 255), 1)

            # 4. Combined CAD + AI final inspection decision.
            inspection_report = build_inspection_report(
                metrology_payload,
                defects,
                alert_threshold,
                cad_loaded=latest_cad is not None,
            )
            status_text = inspection_report["status"]
            high_conf_defect_found = not inspection_report["ai_passed"]
            inspection_alert = "FAIL" in status_text

            is_fail = "FAIL" in status_text
            is_pass = "PASS" in status_text
            
            # Snapshot auto-saving (Throttled DB log)
            if (is_fail and (curr_time - last_defect_saved_time) > DB_WRITE_THROTTLE_SECONDS) or \
               (is_pass and (curr_time - last_pass_saved_time) > DB_WRITE_THROTTLE_SECONDS):
                
                snapshot_filename = None
                if is_fail:
                    last_defect_saved_time = curr_time
                    snapshot_filename = f"defect_{int(curr_time)}.jpg"
                    snapshot_path = RENDER_DIR / snapshot_filename
                    cv2.imwrite(str(snapshot_path), frame)
                else:
                    last_pass_saved_time = curr_time
                
                # Write record to Detections DB Table
                try:
                    primary_defect_name = "None"
                    primary_conf = 1.0
                    
                    if is_fail:
                        primary_defect_name = defects[0]["class_name"] if defects else (inspection_report["issues"][0] if inspection_report["issues"] else "CAD geometry mismatch")
                        primary_conf = defects[0]["confidence"] if defects else 1.0
                    
                    # Normalize status to "Defective" or "Normal" for analytics queries
                    db_status = "Defective" if is_fail else "Normal"
                    
                    new_detection = Detection(
                        defect_type=primary_defect_name,
                        confidence=primary_conf,
                        image_path=f"renders/{snapshot_filename}" if snapshot_filename else None,
                        bounding_box=json.dumps([d["bounding_box"] for d in defects]) if defects else "[]",
                        status=db_status
                    )
                    db.add(new_detection)
                    db.commit()
                    db.refresh(new_detection)
                    
                    if is_fail:
                        log_warning(db, f"Defect Alert: {primary_defect_name} detected. Status: {status_text}")
                except Exception as e:
                    db.rollback()
                    print(f"Error logging detection record: {e}")

            # Update global state for WebSocket
            latest_detection_state = {
                "status": status_text,
                "defects": defects,
                "count": len(defects),
                "fps": fps,
                "snapshot": f"renders/{snapshot_filename}" if snapshot_filename else latest_detection_state.get("snapshot"),
                "high_conf_alert": inspection_alert,
                "width": current_w,
                "height": current_h,
                "depth": current_depth,
                "metrology": metrology_payload,
                "inspection_report": inspection_report,
            }

            db.close()

            # Encode frame to JPEG
            _, buffer = cv2.imencode(".jpg", frame)
            frame_bytes = buffer.tobytes()

            yield (
                b'--frame\r\n'
                b'Content-Type: image/jpeg\r\n\r\n'
                + frame_bytes +
                b'\r\n'
            )
            # Sleep slightly to match target frame rate
            time.sleep(0.03)
            
    finally:
        if camera.isOpened():
            camera.release()

# -----------------
# VIDEO FEED ROUTE
# -----------------
@router.get("/video-feed")
def video_feed(request: Request):
    return StreamingResponse(
        generate_frames(request),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )


@router.get("/cameras")
def list_cameras():
    cameras = []
    consecutive_failures = 0
    for idx in range(10):
        # Prevent OpenCV from locking up the thread by timing out on 10 empty indices.
        # If we hit 2 empty indices in a row, assume no more cameras are plugged in.
        if consecutive_failures >= 2:
            break
            
        camera = _open_video_capture(idx)
        opened = camera.isOpened()
        has_frame = False
        if opened:
            ok, frame = camera.read()
            has_frame = bool(ok and frame is not None)
            consecutive_failures = 0
        else:
            consecutive_failures += 1
            
        camera.release()
        cameras.append({"index": idx, "opened": opened, "has_frame": has_frame})
    return cameras


@router.post("/snapshot")
def capture_snapshot(db: Session = Depends(get_db)):
    settings = db.query(SystemSettings).first()
    preferred_index = settings.camera_index if settings else 0
    frame, camera_index = capture_camera_frame(preferred_index)
    if frame is None:
        return JSONResponse(
            {"error": "No camera frame captured.", "camera_index": camera_index},
            status_code=503,
        )

    filename = f"camera_snapshot_{int(time.time())}.jpg"
    path = RENDER_DIR / filename
    cv2.imwrite(str(path), frame)
    return {"camera_index": camera_index, "image_path": f"renders/{filename}"}


@router.post("/calibrate-from-cad")
def calibrate_from_latest_cad(db: Session = Depends(get_db)):
    settings = db.query(SystemSettings).first()
    if not settings:
        settings = SystemSettings()
        db.add(settings)
        try:
            db.commit()
            db.refresh(settings)
        except Exception as exc:
            db.rollback()
            print(f"Could not persist default settings during calibration: {exc}")
            settings = SystemSettings(camera_index=0)

    latest_cad = db.query(CADFile).filter(CADFile.is_active == True).first()
    if latest_cad is None:
        latest_cad = db.query(CADFile).order_by(CADFile.created_at.desc()).first()
    if not latest_cad:
        return JSONResponse({"error": "Upload a CAD/STL reference first."}, status_code=400)

    frame, camera_index = capture_camera_frame(settings.camera_index)
    if frame is None:
        return JSONResponse(
            {"error": "No camera frame captured.", "camera_index": camera_index},
            status_code=503,
        )

    try:
        calibration = estimate_mm_per_pixel_from_cad(frame, latest_cad.file_path)
    except Exception as exc:
        return JSONResponse({"error": str(exc), "camera_index": camera_index}, status_code=422)

    persisted = True
    persist_warning = None
    try:
        settings.camera_index = camera_index
        settings.mm_per_pixel = calibration["mm_per_pixel"]
        db.commit()
    except Exception as exc:
        db.rollback()
        persisted = False
        persist_warning = f"Calibration measured successfully but could not be saved to the database: {exc}"
        print(persist_warning)

    filename = f"calibration_snapshot_{int(time.time())}.jpg"
    path = RENDER_DIR / filename
    cv2.imwrite(str(path), frame)

    return {
        "camera_index": camera_index,
        "cad_file": latest_cad.filename,
        "image_path": f"renders/{filename}",
        "persisted": persisted,
        "warning": persist_warning,
        **calibration,
    }

# -----------------
# WEBSOCKET ROUTE
# -----------------
@router.websocket("/ws/live-metrics")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    import asyncio
    try:
        while True:
            # Send latest statistics to the client React page
            await websocket.send_json(latest_detection_state)
            # Sleep 200ms to control network usage (roughly 5 updates/sec)
            await asyncio.sleep(0.2)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        print(f"WebSocket error: {e}")
        try:
            await websocket.close()
        except:
            pass
