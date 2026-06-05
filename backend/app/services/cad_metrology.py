from __future__ import annotations

import json
import math
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Union

import cv2
import numpy as np

from app.services.freecad_geometry import FREECAD_CMD


SUPPORTED_CAD_EXTENSIONS = {".dxf", ".step", ".stp", ".iges", ".igs", ".stl"}


@dataclass
class CadCircle:
    cx: float
    cy: float
    radius: float
    kind: str = "hole"

    @property
    def diameter(self) -> float:
        return self.radius * 2.0


@dataclass
class CadProfile2D:
    file_path: str
    file_type: str
    width_mm: float = 0.0
    height_mm: float = 0.0
    depth_mm: Optional[float] = None
    min_x: float = 0.0
    min_y: float = 0.0
    max_x: float = 0.0
    max_y: float = 0.0
    polylines: list[np.ndarray] = field(default_factory=list)
    circles: list[CadCircle] = field(default_factory=list)
    source_note: str = ""


@dataclass
class FeatureResult:
    name: str
    passed: bool
    measured: Optional[float] = None
    expected: Optional[float] = None
    tolerance: Optional[float] = None
    message: str = ""

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "passed": self.passed,
            "measured": None if self.measured is None else round(self.measured, 4),
            "expected": None if self.expected is None else round(self.expected, 4),
            "tolerance": self.tolerance,
            "message": self.message,
        }


@dataclass
class MetrologyResult:
    object_present: bool = False
    passed: bool = False
    status: str = "AWAITING COMPONENT"
    measured_width_mm: float = 0.0
    measured_height_mm: float = 0.0
    measured_depth_mm: Optional[float] = None
    expected_width_mm: float = 0.0
    expected_height_mm: float = 0.0
    expected_depth_mm: Optional[float] = None
    dimension_passed: bool = False
    feature_passed: bool = False
    contour_passed: bool = True
    wrong_object: bool = False
    contour_score: Optional[float] = None
    contour_passed: bool = True
    issues: list[str] = field(default_factory=list)
    features: list[FeatureResult] = field(default_factory=list)
    contour: Optional[np.ndarray] = None
    roi: Optional[tuple[int, int, int, int]] = None
    detected_holes: list[dict[str, float]] = field(default_factory=list)
    detected_cutouts: list[np.ndarray] = field(default_factory=list)
    cutout_measurements: list[dict[str, float]] = field(default_factory=list)
    outer_radial_features: list[dict[str, float]] = field(default_factory=list)
    expected_features: list[dict[str, Union[float, str, int]]] = field(default_factory=list)
    cad_guided_holes: bool = False

    def as_dict(self) -> dict:
        return {
            "object_present": self.object_present,
            "passed": self.passed,
            "status": self.status,
            "measured_width_mm": round(self.measured_width_mm, 4),
            "measured_height_mm": round(self.measured_height_mm, 4),
            "measured_depth_mm": self.measured_depth_mm,
            "expected_width_mm": round(self.expected_width_mm, 4),
            "expected_height_mm": round(self.expected_height_mm, 4),
            "expected_depth_mm": self.expected_depth_mm,
            "dimension_passed": self.dimension_passed,
            "feature_passed": self.feature_passed,
            "contour_score": self.contour_score,
            "contour_passed": self.contour_passed,
            "wrong_object": self.wrong_object,
            "issues": self.issues,
            "features": [feature.as_dict() for feature in self.features],
            "expected_features": self.expected_features,
            "depth_note": "Depth is CAD reference only with a single 2D camera.",
        }


_PROFILE_CACHE: dict[tuple[str, float], CadProfile2D] = {}


def load_cad_profile(file_path: str) -> CadProfile2D:
    path = Path(file_path)
    key = (str(path.resolve()), path.stat().st_mtime if path.exists() else 0.0)
    if key in _PROFILE_CACHE:
        return _PROFILE_CACHE[key]

    ext = path.suffix.lower()
    if ext == ".dxf":
        profile = _load_dxf_profile(path)
    elif ext in {".step", ".stp", ".iges", ".igs"}:
        profile = _load_freecad_projected_profile(path)
    elif ext == ".stl":
        profile = _load_stl_profile(path)
    else:
        raise ValueError(f"Unsupported CAD format for metrology: {ext}")

    _classify_profile_holes(profile)
    _PROFILE_CACHE.clear()
    _PROFILE_CACHE[key] = profile
    return profile


def _is_profile_round_like(profile: CadProfile2D) -> bool:
    if not profile.polylines:
        return False
    polylines = [np.asarray(p, dtype=np.float32) for p in profile.polylines if len(p) >= 3]
    if not polylines:
        return False
    outer = max(polylines, key=lambda p: abs(cv2.contourArea(p.reshape(-1, 1, 2))))
    hull = cv2.convexHull(outer.reshape(-1, 1, 2))
    area = abs(cv2.contourArea(hull))
    perim = cv2.arcLength(hull, True)
    if perim == 0:
        return False
    circularity = (4.0 * math.pi * area) / (perim * perim)
    return circularity > 0.96


def cad_reference_specs(file_path: str) -> dict:
    profile = load_cad_profile(file_path)
    reference_features = _cad_reference_features(profile)
    width = float(profile.width_mm or 0.0)
    height = float(profile.height_mm or 0.0)
    depth = profile.depth_mm
    
    is_round_like = _is_profile_round_like(profile)

    specs: list[dict[str, Union[str, float, None]]] = []
    shape_type = "circular" if is_round_like else "general"
    if is_round_like:
        outer_diameter = (width + height) / 2.0
        specs.append({"label": "Outer Diameter", "value": round(outer_diameter, 2), "unit": "mm"})
        if depth is not None:
            specs.append({"label": "Thickness", "value": round(float(depth), 2), "unit": "mm"})

        holes = [circle for circle in profile.circles if circle.kind == "hole"]
        feature_circles = [circle for circle in profile.circles if circle.kind != "hole"]
        if holes:
            circles = sorted(holes, key=lambda circle: circle.diameter, reverse=True)
            center = np.array([(profile.min_x + profile.max_x) / 2.0, (profile.min_y + profile.max_y) / 2.0], dtype=np.float64)
            center_circle = min(
                circles,
                key=lambda circle: math.hypot(circle.cx - center[0], circle.cy - center[1]),
            )
            specs.append({"label": "Center Bore Radius", "value": round(center_circle.radius, 2), "unit": "mm"})

            pattern_circles = [circle for circle in circles if circle is not center_circle]
            specs.append({"label": "Pattern Hole Count", "value": len(pattern_circles), "unit": ""})
            grouped = _group_nominal_values([circle.radius for circle in pattern_circles])
            if grouped:
                specs.append({"label": "Pattern Hole Radii", "value": grouped, "unit": "mm"})
            if pattern_circles:
                pitch_radii = [math.hypot(circle.cx - center[0], circle.cy - center[1]) for circle in pattern_circles]
                specs.append({"label": "Pitch Circle Diameter", "value": round(float(np.median(pitch_radii)) * 2.0, 2), "unit": "mm"})
        if feature_circles:
            grouped_features = _group_nominal_values([circle.radius for circle in feature_circles], tolerance=0.25)
            specs.append({"label": "Circular Feature Count", "value": len(feature_circles), "unit": ""})
            if grouped_features:
                specs.append({"label": "Circular Feature Radii", "value": grouped_features, "unit": "mm"})

        radial = _cad_outer_radial_specs(profile)
        if radial:
            if radial.get("tip_count", 0) >= 4:
                specs.append({"label": "Outer Tooth/Spike Count", "value": int(radial["tip_count"]), "unit": ""})
            specs.append({"label": "Outer Tip Radius", "value": round(radial["tip_radius_mm"], 2), "unit": "mm"})
            specs.append({"label": "Outer Root Radius", "value": round(radial["root_radius_mm"], 2), "unit": "mm"})
    else:
        specs.extend(
            [
                {"label": "Target Width", "value": round(width, 2), "unit": "mm"},
                {"label": "Target Height", "value": round(height, 2), "unit": "mm"},
            ]
        )
        if depth is not None:
            specs.append({"label": "Target Depth", "value": round(float(depth), 2), "unit": "mm"})
        if profile.circles:
            specs.append({"label": "Circular Feature Count", "value": len(profile.circles), "unit": ""})
            grouped = _group_nominal_values([circle.radius for circle in profile.circles])
            if grouped:
                specs.append({"label": "Circle Radii", "value": grouped, "unit": "mm"})
        if len(profile.polylines) > 1:
            specs.append({"label": "CAD Contour Features", "value": len(profile.polylines), "unit": ""})

    return {
        "shape_type": shape_type,
        "source_note": profile.source_note,
        "specs": specs,
        "features": reference_features,
        "feature_count": len(reference_features),
    }


def _group_nominal_values(values: list[float], tolerance: float = 0.15) -> str:
    if not values:
        return ""
    groups: list[list[float]] = []
    for value in sorted(values):
        for group in groups:
            if abs(float(np.median(group)) - value) <= tolerance:
                group.append(value)
                break
        else:
            groups.append([value])
    labels = []
    for group in groups:
        nominal = float(np.median(group))
        labels.append(f"{len(group)}x {nominal:.2f}")
    return ", ".join(labels)


def _classify_profile_holes(profile: CadProfile2D) -> None:
    """Tag CAD circles as center bore / bolt hole / small hole for round parts."""
    if not profile.circles:
        return

    long_side = max(profile.width_mm, profile.height_mm)
    short_side = min(profile.width_mm, profile.height_mm)
    if long_side <= 0 or short_side <= 0:
        return
    if abs(long_side - short_side) / long_side > 0.08:
        return

    center = np.array([(profile.min_x + profile.max_x) / 2.0, (profile.min_y + profile.max_y) / 2.0], dtype=np.float64)
    ranked = sorted(profile.circles, key=lambda circle: circle.radius, reverse=True)
    if not ranked:
        return

    center_bore = min(
        ranked,
        key=lambda circle: math.hypot(circle.cx - center[0], circle.cy - center[1]),
    )
    center_bore.kind = "hole"
    remaining = [circle for circle in ranked if circle is not center_bore]

    if not remaining:
        return

    radii = np.array([circle.radius for circle in remaining], dtype=np.float64)
    median_radius = float(np.median(radii))
    for circle in remaining:
        if circle.radius <= median_radius * 0.72:
            circle.kind = "hole"
        elif circle.radius >= median_radius * 1.15:
            circle.kind = "hole"
        else:
            circle.kind = "hole"

    profile.circles = _dedupe_circles([center_bore] + remaining, tolerance=0.35)


def _dedupe_circles(circles: list[CadCircle], tolerance: float = 0.01) -> list[CadCircle]:
    unique: list[CadCircle] = []
    for circle in sorted(circles, key=lambda item: (item.cx, item.cy, item.radius)):
        duplicate_idx = None
        for idx, existing in enumerate(unique):
            same_center = math.hypot(circle.cx - existing.cx, circle.cy - existing.cy) <= tolerance
            same_radius = abs(circle.radius - existing.radius) <= tolerance
            if same_center and same_radius:
                duplicate_idx = idx
                break
        if duplicate_idx is None:
            unique.append(circle)
        elif unique[duplicate_idx].kind != "hole" and circle.kind == "hole":
            unique[duplicate_idx] = circle
    return unique


def _cad_reference_features(profile: CadProfile2D) -> list[dict[str, Union[float, str, int]]]:
    features: list[dict[str, Union[float, str, int]]] = []
    for idx, circle in enumerate(sorted(profile.circles, key=lambda c: (c.radius, c.cx, c.cy)), start=1):
        features.append(
            {
                "type": "circle",
                "name": f"circle_{idx}",
                "kind": circle.kind,
                "cx_mm": round(float(circle.cx), 4),
                "cy_mm": round(float(circle.cy), 4),
                "radius_mm": round(float(circle.radius), 4),
                "diameter_mm": round(float(circle.diameter), 4),
            }
        )

    radial_features = _cad_outer_radial_feature_specs(profile)
    for idx, feature in enumerate(radial_features, start=1):
        features.append(
            {
                "type": f"outer_{feature['kind']}",
                "name": f"outer_{feature['kind']}_{idx}",
                "radius_mm": round(float(feature["radius_mm"]), 4),
                "angle_deg": round(float(feature["angle_deg"]), 2),
            }
        )

    contour_count = len([polyline for polyline in profile.polylines if len(polyline) >= 3])
    if contour_count:
        features.append(
            {
                "type": "contour_set",
                "name": "cad_contours",
                "count": contour_count,
            }
        )
    return features


def _rectify_perspective(frame: np.ndarray, contour: np.ndarray, expected_long_px: float, expected_short_px: float) -> np.ndarray:
    """Automatically flattens perspective distortion by warping the outer contour's minAreaRect to the expected CAD dimensions."""
    if frame is None or len(contour) < 5:
        return frame
    try:
        rect = cv2.minAreaRect(contour)
        box = cv2.boxPoints(rect)
        rect_pts = np.zeros((4, 2), dtype=np.float32)
        s = box.sum(axis=1)
        rect_pts[0] = box[np.argmin(s)]
        rect_pts[2] = box[np.argmax(s)]
        diff = np.diff(box, axis=1)
        rect_pts[1] = box[np.argmin(diff)]
        rect_pts[3] = box[np.argmax(diff)]
        
        widthA = np.linalg.norm(rect_pts[2] - rect_pts[3])
        heightA = np.linalg.norm(rect_pts[1] - rect_pts[2])
        if widthA >= heightA:
            dst_w, dst_h = expected_long_px, expected_short_px
        else:
            dst_w, dst_h = expected_short_px, expected_long_px
            
        x, y, _, _ = cv2.boundingRect(contour)
        dst = np.array([
            [x, y],
            [x + dst_w - 1, y],
            [x + dst_w - 1, y + dst_h - 1],
            [x, y + dst_h - 1]], dtype=np.float32)

        M = cv2.getPerspectiveTransform(rect_pts, dst)
        return cv2.warpPerspective(frame, M, (frame.shape[1], frame.shape[0]))
    except Exception:
        return frame


def inspect_frame_against_cad(
    frame: np.ndarray,
    cad_path: str,
    mm_per_px_x: float = 0.455,
    mm_per_px_y: float = 0.620,
    dimension_tolerance_mm: float = 1.0,
    feature_tolerance_mm: float = 1.0,
    contour_threshold: float = 5.0,
    fg_mask: Optional[np.ndarray] = None,
) -> MetrologyResult:
    profile = load_cad_profile(cad_path)
    result = MetrologyResult(
        expected_width_mm=max(profile.width_mm, profile.height_mm),
        expected_height_mm=min(profile.width_mm, profile.height_mm),
        expected_depth_mm=profile.depth_mm,
        measured_depth_mm=profile.depth_mm,
        expected_features=_cad_reference_features(profile),
    )

    if frame is None or frame.size == 0:
        result.issues.append("Empty camera frame.")
        return result

    expected_long_px = result.expected_width_mm / max(mm_per_px_x, 1e-6)
    expected_short_px = result.expected_height_mm / max(mm_per_px_y, 1e-6)
    contour_data = _find_primary_part(
        frame,
        expected_long_px=expected_long_px,
        expected_short_px=expected_short_px,
        fg_mask=fg_mask,
    )
    if contour_data is None:
        result.issues.append("No component found in inspection zone.")
        return result

    # --- DYNAMIC AUTO-CALIBRATION (Z-HEIGHT INVARIANCE) ---
    contour, roi, all_contours, hierarchy = contour_data
    
    is_round_like = _is_profile_round_like(profile)
    
    if is_round_like:
        _, radius_px = cv2.minEnclosingCircle(contour)
        measured_long_px = radius_px * 2.0
        measured_short_px = radius_px * 2.0
    else:
        rect = cv2.minAreaRect(contour)
        w_px, h_px = rect[1]
        measured_long_px = max(w_px, h_px)
        measured_short_px = min(w_px, h_px)
        
    result.object_present = True
    result.roi = roi

    if is_round_like:
        contour = _smooth_round_display_contour(contour)
    result.contour = contour

    expected_holes = [circle for circle in profile.circles if circle.kind == "hole"]
    if is_round_like and not expected_holes and profile.circles:
        expected_holes = list(profile.circles)

    if is_round_like:
        pass

    if False:  # Disable rigid cad_guided_holes to allow true physical hole detection
        pass
    else:
        result.detected_cutouts = _detect_internal_cutouts_from_frame(frame, contour)
        contour_count = len([p for p in profile.polylines if len(p) >= 3])
        if contour_count <= 1 and not is_round_like:
            result.detected_cutouts = []
        
        avg_mm_per_px = (mm_per_px_x + mm_per_px_y) / 2.0
        
        # -----------------------------------------------------

        if result.detected_cutouts:
            result.cutout_measurements = _measure_cutouts(result.detected_cutouts, avg_mm_per_px)
        else:
            result.cutout_measurements = []
            
        result.detected_holes = []
        for cutout in result.cutout_measurements:
            result.detected_holes.append({
                "cx": cutout["cx"],
                "cy": cutout["cy"],
                "radius_px": cutout["radius_px"],
                "radius_mm": cutout["radius_mm"],
                "diameter_mm": cutout["diameter_mm"],
                "score": cutout["area_mm2"],
                "contour": cutout.get("contour"),
            })

    avg_mm_per_px = (mm_per_px_x + mm_per_px_y) / 2.0
    if result.cad_guided_holes:
        for hole in result.detected_holes:
            if "radius_mm" not in hole:
                hole["radius_mm"] = hole["radius_px"] * avg_mm_per_px
                hole["diameter_mm"] = 2.0 * hole["radius_mm"]

    result.outer_radial_features = _measure_outer_radial_features(contour, avg_mm_per_px)

    measurement_contour = _outer_measurement_contour(contour)
    rect = cv2.minAreaRect(measurement_contour)
    (_, _), (w_px, h_px), _ = rect
    long_px, short_px = max(w_px, h_px), min(w_px, h_px)
    if is_round_like and result.cad_guided_holes:
        pass
        avg_mm_per_px = (mm_per_px_x + mm_per_px_y) / 2.0
    
    if not is_round_like:
        measured_w = long_px * mm_per_px_x
        measured_h = short_px * mm_per_px_y
    else:
        measured_w = measured_long_px * mm_per_px_x
        measured_h = measured_short_px * mm_per_px_y

    result.measured_width_mm = measured_w
    result.measured_height_mm = measured_h

    w_delta = abs(measured_w - result.expected_width_mm)
    h_delta = abs(measured_h - result.expected_height_mm)

    if is_round_like:
        expected_od = (result.expected_width_mm + result.expected_height_mm) / 2.0
        measured_od = (measured_w + measured_h) / 2.0
        od_delta = abs(measured_od - expected_od)
        effective_dim_tol = max(dimension_tolerance_mm, expected_od * 0.05)
        result.dimension_passed = (od_delta <= effective_dim_tol)
        result.features.append(
            FeatureResult("outer_diameter", result.dimension_passed, measured_od, expected_od, effective_dim_tol)
        )
    else:
        result.dimension_passed = (
            w_delta <= dimension_tolerance_mm and h_delta <= dimension_tolerance_mm
        )
        result.features.append(
            FeatureResult("width", w_delta <= dimension_tolerance_mm, measured_w, result.expected_width_mm, dimension_tolerance_mm)
        )
        result.features.append(
            FeatureResult("height", h_delta <= dimension_tolerance_mm, measured_h, result.expected_height_mm, dimension_tolerance_mm)
        )
        result.features.append(
            FeatureResult(
                "depth",
                True,
                profile.depth_mm,
                profile.depth_mm,
                None,
                "CAD-only with one 2D camera; add side/depth camera for physical depth verification.",
            )
        )

    hole_features = _check_holes(
        profile,
        frame,
        contour,
        all_contours,
        hierarchy,
        roi,
        mm_per_px_x,
        mm_per_px_y,
        feature_tolerance_mm,
        result.detected_holes,
    )
    if result.cad_guided_holes:
        mm_per_px_x, mm_per_px_y = _recalibrate_hole_measurements(
            result.detected_holes,
            mm_per_px_x,
            mm_per_px_y,
        )
        _finalize_cad_hole_measurements(result.detected_holes, mm_per_px_x, mm_per_px_y)
        result.detected_holes = _dedupe_detected_holes(result.detected_holes)
    else:
        for hole in result.detected_holes:
            if "radius_mm" not in hole:
                hole["radius_mm"] = hole["radius_px"] * avg_mm_per_px
                hole["diameter_mm"] = 2.0 * hole["radius_mm"]
    result.features.extend(hole_features)

    contour_score = _contour_score(profile, contour, frame.shape[:2])
    if contour_score is not None:
        effective_contour_threshold = contour_threshold
        result.contour_score = contour_score
        result.contour_passed = contour_score <= effective_contour_threshold
        result.features.append(
            FeatureResult(
                "outline_curves_fillets",
                result.contour_passed,
                contour_score,
                0.0,
                effective_contour_threshold,
                "Shape score compares visible CAD outline, including curves and fillets, against the camera contour.",
            )
        )

    contour_features = _check_registered_contour_features(
        profile,
        frame,
        contour,
        feature_tolerance_mm,
    )
    result.features.extend(contour_features)
    result.features.extend(
        _check_outer_radial_features(
            profile,
            result.outer_radial_features,
            feature_tolerance_mm,
        )
    )

    # Detect wrong object using multiple signals:
    # 1) Shape score alone > 5.0 → definitely a different part
    # 2) Shape score > 1.2 AND dimension mismatch > 12% → wrong part confirmed
    #    (correct parts typically score < 1.0; wrong parts score 1.5+)
    # 3) Area mismatch alone > 50% → completely different size part
    # 4) hole_count mismatch only triggers wrong_object when combined with bad shape score
    if result.contour_score is not None:
        expected_area = max(result.expected_width_mm * result.expected_height_mm, 1.0)
        measured_area = max(result.measured_width_mm * result.measured_height_mm, 1.0)
        area_mismatch_pct = abs(measured_area - expected_area) / expected_area

        if result.contour_score > 5.0:
            result.wrong_object = True
        elif result.contour_score > 1.2 and area_mismatch_pct > 0.12:
            result.wrong_object = True
        elif area_mismatch_pct > 0.50:  # 50% area mismatch = definitely wrong object
            result.wrong_object = True

    # hole_count mismatch alone is NOT enough to flag wrong object —
    # camera noise can easily detect ±3 extra contours on the correct part.
    # Only flag wrong_object if hole_count fails AND the shape score is also suspicious.
    failed_features = [f.name for f in result.features if not f.passed]
    if "hole_count" in failed_features and result.contour_score is not None and result.contour_score > 1.0:
        result.wrong_object = True

    total_features = len(result.features)
    passed_features = sum(1 for f in result.features if f.passed)
    result.feature_passed = total_features == 0 or (passed_features / max(total_features, 1)) >= 0.90
    result.passed = result.dimension_passed and result.feature_passed and result.contour_passed and not result.wrong_object

    if result.wrong_object:
        result.passed = False
        result.status = "FAIL (WRONG OBJECT)"
        result.issues = ["Wrong object detected — shape does not match active CAD reference."]
    elif result.passed:
        result.status = "PASS"
    else:
        failed = [feature.name for feature in result.features if not feature.passed]
        result.issues = failed or ["Metrology out of tolerance."]
        result.status = "FAIL (CAD MISMATCH)"

    return result


def estimate_mm_per_pixel_from_cad(frame: np.ndarray, cad_path: str) -> dict:
    profile = load_cad_profile(cad_path)
    contour_data = _find_primary_part(frame)
    if contour_data is None:
        raise ValueError("No component found for calibration.")

    contour, _, _, _ = contour_data

    # Safeguard: Prevent calibration on the wrong object!
    shape_score = _contour_score(profile, contour, frame.shape[:2])
    if shape_score is not None and shape_score > 1.5:
        raise ValueError(f"Calibration object shape does not match CAD profile (score: {shape_score:.3f}). Please place the correct reference object under the camera.")

    is_round_like = _is_profile_round_like(profile)

    if is_round_like:
        _, radius_px = cv2.minEnclosingCircle(contour)
        measured_long_px = radius_px * 2.0
        expected_od = (profile.width_mm + profile.height_mm) / 2.0
        mm_per_pixel = expected_od / max(measured_long_px, 1.0)
        x_scale = mm_per_pixel
        y_scale = mm_per_pixel
        long_px = measured_long_px
    else:
        rect = cv2.minAreaRect(contour)
        w_px, h_px = rect[1]
        measured_long_px = max(w_px, h_px)
        
        expected_long_mm = max(profile.width_mm, profile.height_mm)
        if measured_long_px <= 0 or expected_long_mm <= 0:
            raise ValueError("Invalid contour bounding box for calibration.")
            
        mm_per_pixel = expected_long_mm / measured_long_px
        x_scale = mm_per_pixel
        y_scale = mm_per_pixel
        
        # Calculate a stable proxy pixel dimension for the frontend payload
        long_px = profile.width_mm / mm_per_pixel
    return {
        "mm_per_pixel": mm_per_pixel,
        "x_scale": x_scale,
        "y_scale": y_scale,
        "observed_width_px": long_px,
        "observed_height_px": long_px,
        "expected_width_mm": profile.width_mm,
        "expected_height_mm": profile.height_mm,
    }


def draw_metrology_overlay(frame: np.ndarray, result: MetrologyResult) -> np.ndarray:
    if frame is None:
        return frame
        
    is_wrong_object = (not result.contour_passed) or result.wrong_object
    
    # Outer contour color based on dimension check ONLY (not holes)
    # If the macro-shape is wrong, or the dimensions are wrong, the outer contour must be RED.
    color = (0, 220, 0) if (result.dimension_passed and not is_wrong_object) else (0, 0, 255)
    feature_color = (0, 0, 255)
    label_color = (70, 255, 70)
    if result.roi:
        x, y, w, h = result.roi
        cv2.rectangle(frame, (x, y), (x + w, y + h), (230, 230, 230), 1)
        cv2.putText(frame, "Inspection Zone", (x, max(16, y - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (230, 230, 230), 1)
    if result.contour is not None:
        cv2.drawContours(frame, [result.contour], -1, color, 2)
    # Don't draw raw cutout polygon contours — they produce incomplete hexagonal shapes.
    # Instead, draw smooth fitted circles from detected_holes below.

    label_slots: list[tuple[int, int, int, int]] = []
    for hole in sorted(result.detected_holes, key=lambda item: item.get("radius_px", 0.0), reverse=True):
        center = (int(round(hole["cx"])), int(round(hole["cy"])))
        radius = int(round(hole["radius_px"]))
        expected_mm = float(hole.get("expected_radius_mm") or 0.0)
        measured_mm = float(hole.get("radius_mm") or 0.0)
        circularity = float(hole.get("circularity", 1.0))
        
        is_hole = circularity >= 0.80
        
        # If the macro-shape of the object is a complete mismatch (e.g. wrong object), force all features to RED
        force_red = is_wrong_object
        
        if not is_hole:
            # It's a shaped cutout (slot, wedge, keyway) - verified by the contour engine
            if force_red:
                hole_color = feature_color
                label_color_hole = (80, 80, 255)
            elif hole.get("passed", False):
                hole_color = (0, 220, 0)
                label_color_hole = (70, 255, 70)
            elif expected_mm > 0 and abs(measured_mm - expected_mm) / max(expected_mm, 0.01) <= 0.15:
                hole_color = (0, 220, 0)
                label_color_hole = (70, 255, 70)
            elif expected_mm <= 0:
                # No CAD reference (extra hole) — it's a defect!
                hole_color = (0, 255, 255) if result.passed else feature_color
                label_color_hole = (150, 255, 255) if result.passed else (80, 80, 255)
            else:
                hole_color = (0, 255, 255) if result.passed else feature_color
                label_color_hole = (150, 255, 255) if result.passed else (80, 80, 255)
            
            if "contour" in hole and hole["contour"] is not None:
                cv2.drawContours(frame, [hole["contour"]], -1, hole_color, 2)
            else:
                cv2.circle(frame, center, max(2, radius), hole_color, 2)
                
            w_mm = float(hole.get("width_mm", measured_mm * 2))
            h_mm = float(hole.get("height_mm", measured_mm * 2))
            label = f"{max(w_mm, h_mm):.1f}x{min(w_mm, h_mm):.1f} mm"
            
        else:
            # Green if: explicitly passed, within 15% tolerance
            if force_red:
                hole_color = feature_color
                label_color_hole = (80, 80, 255)
            elif hole.get("passed", False):
                hole_color = (0, 220, 0)
                label_color_hole = (70, 255, 70)
            elif expected_mm > 0 and abs(measured_mm - expected_mm) / max(expected_mm, 0.01) <= 0.15:
                hole_color = (0, 220, 0)
                label_color_hole = (70, 255, 70)
            elif expected_mm <= 0:
                # No CAD reference (extra hole) — it's a defect!
                hole_color = (0, 255, 255) if result.passed else feature_color
                label_color_hole = (150, 255, 255) if result.passed else (80, 80, 255)
            else:
                hole_color = (0, 255, 255) if result.passed else feature_color
                label_color_hole = (150, 255, 255) if result.passed else (80, 80, 255)
            
            # Draw the exact physical trace of the hole (or fallback to synthetic circle)
            if "contour" in hole and hole["contour"] is not None:
                cv2.drawContours(frame, [hole["contour"]], -1, hole_color, 2)
            else:
                cv2.circle(frame, center, max(2, radius), hole_color, 2)
                
            label = f"R:{measured_mm:.2f} mm"

        cv2.circle(frame, center, 2, hole_color, -1)
        
        label_x = center[0] + max(6, radius // 2)
        label_y = center[1] - max(8, radius + 6)
        for _ in range(6):
            overlap = False
            for sx, sy, sw, sh in label_slots:
                if abs(label_x - sx) < sw and abs(label_y - sy) < sh:
                    overlap = True
                    break
            if not overlap:
                break
            label_y -= 14
        cv2.putText(
            frame,
            label,
            (label_x, label_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.38,
            label_color_hole,
            1,
        )
        label_slots.append((label_x, label_y - 12, max(70, len(label) * 7), 16))

    lines = [
        f"CAD METROLOGY: {result.status}",
    ]
    if result.expected_features:
        lines.append(f"Features checked: {len(result.expected_features)}")
    if result.contour_score is not None:
        lines.append(f"Shape score {result.contour_score:.3f}")
    if result.issues:
        lines.append("Fail: " + ", ".join(result.issues[:3]))

    cv2.rectangle(frame, (8, 56), (390, 56 + 22 * len(lines)), (10, 10, 10), -1)
    for idx, line in enumerate(lines):
        cv2.putText(frame, line, (16, 76 + 22 * idx), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color if idx == 0 else (240, 240, 240), 1)
    return frame


def _load_dxf_profile(path: Path) -> CadProfile2D:
    try:
        import ezdxf
    except ImportError as exc:
        raise RuntimeError("DXF metrology requires ezdxf. Install ezdxf in the backend environment.") from exc

    doc = ezdxf.readfile(str(path))
    msp = doc.modelspace()
    polylines: list[np.ndarray] = []
    circles: list[CadCircle] = []
    vertices: list[tuple[float, float]] = []

    for entity in msp:
        etype = entity.dxftype()
        if etype == "LWPOLYLINE":
            with entity.points("xy") as pts:
                arr = np.array(list(pts), dtype=np.float64)
            if len(arr) >= 2:
                polylines.append(arr)
                vertices.extend(map(tuple, arr))
        elif etype == "POLYLINE":
            arr = np.array([[v.dxf.location.x, v.dxf.location.y] for v in entity.vertices], dtype=np.float64)
            if len(arr) >= 2:
                polylines.append(arr)
                vertices.extend(map(tuple, arr))
        elif etype == "LINE":
            arr = np.array([[entity.dxf.start.x, entity.dxf.start.y], [entity.dxf.end.x, entity.dxf.end.y]], dtype=np.float64)
            polylines.append(arr)
            vertices.extend(map(tuple, arr))
        elif etype == "CIRCLE":
            cx, cy, r = entity.dxf.center.x, entity.dxf.center.y, float(entity.dxf.radius)
            circles.append(CadCircle(cx, cy, r))
            vertices.extend([(cx - r, cy - r), (cx + r, cy + r)])
        elif etype == "ARC":
            pts = _arc_points(entity.dxf.center.x, entity.dxf.center.y, entity.dxf.radius, entity.dxf.start_angle, entity.dxf.end_angle)
            polylines.append(pts)
            vertices.extend(map(tuple, pts))

    if not vertices:
        raise ValueError(f"No measurable geometry found in {path.name}")

    verts = np.array(vertices, dtype=np.float64)
    min_x, min_y = verts[:, 0].min(), verts[:, 1].min()
    max_x, max_y = verts[:, 0].max(), verts[:, 1].max()
    return CadProfile2D(
        file_path=str(path),
        file_type=path.suffix.lower(),
        width_mm=float(max_x - min_x),
        height_mm=float(max_y - min_y),
        min_x=float(min_x),
        min_y=float(min_y),
        max_x=float(max_x),
        max_y=float(max_y),
        polylines=polylines,
        circles=_dedupe_circles(circles, tolerance=0.25),
        source_note="DXF 2D geometry",
    )


def _sanitize_float(val, default=0.0):
    if val is None:
        return default
    try:
        f = float(val)
        if math.isinf(f) or math.isnan(f):
            return default
        return f
    except (TypeError, ValueError):
        return default

def _load_freecad_projected_profile(path: Path) -> CadProfile2D:
    script = f'''
import json
import math
import Part

shape = Part.Shape()
shape.read(r"{path}")
bbox = shape.BoundBox
circles = []
polylines = []

for edge in shape.Edges:
    curve = edge.Curve
    try:
        points = edge.discretize(Deflection=0.01)
    except Exception:
        points = []
    if points:
        polylines.append([[float(p.x), float(p.y)] for p in points])
    if curve.__class__.__name__ == "Circle" and getattr(edge, "Closed", False):
        center = curve.Center
        circles.append({{"cx": float(center.x), "cy": float(center.y), "radius": float(curve.Radius)}})

print(json.dumps({{
    "width": float(bbox.XLength),
    "height": float(bbox.YLength),
    "depth": float(bbox.ZLength),
    "min_x": float(bbox.XMin),
    "min_y": float(bbox.YMin),
    "max_x": float(bbox.XMax),
    "max_y": float(bbox.YMax),
    "circles": circles,
    "polylines": polylines
}}))
'''
    data = _run_freecad_json(script)
    return CadProfile2D(
        file_path=str(path),
        file_type=path.suffix.lower(),
        width_mm=_sanitize_float(data.get("width")),
        height_mm=_sanitize_float(data.get("height")),
        depth_mm=_sanitize_float(data.get("depth"), default=None),
        min_x=_sanitize_float(data.get("min_x")),
        min_y=_sanitize_float(data.get("min_y")),
        max_x=_sanitize_float(data.get("max_x")),
        max_y=_sanitize_float(data.get("max_y")),
        polylines=[np.array(points, dtype=np.float64) for points in data.get("polylines", []) if len(points) >= 2],
        circles=_dedupe_circles([CadCircle(float(c["cx"]), float(c["cy"]), float(c["radius"])) for c in data.get("circles", [])]),
        source_note="STEP/IGES projected XY geometry from FreeCAD",
    )


def _load_stl_profile(path: Path) -> CadProfile2D:
    import trimesh

    mesh = trimesh.load_mesh(str(path))
    if isinstance(mesh, trimesh.Scene):
        mesh = trimesh.util.concatenate(tuple(mesh.geometry.values()))

    extents = mesh.bounding_box.extents
    bounds = mesh.bounds
    min_x, min_y = float(bounds[0][0]), float(bounds[0][1])
    max_x, max_y = float(bounds[1][0]), float(bounds[1][1])
    width_mm = float(extents[0])
    height_mm = float(extents[1])

    polylines: list[np.ndarray] = []
    circles: list[CadCircle] = []

    try:
        polylines, circles = _extract_top_projection_features(
            np.asarray(mesh.vertices),
            np.asarray(mesh.faces),
            min_x,
            min_y,
            width_mm,
            height_mm,
        )
    except Exception:
        polylines, circles = [], []

    return CadProfile2D(
        file_path=str(path),
        file_type=".stl",
        width_mm=width_mm,
        height_mm=height_mm,
        depth_mm=float(extents[2]),
        min_x=min_x,
        min_y=min_y,
        max_x=max_x,
        max_y=max_y,
        polylines=polylines,
        circles=_dedupe_circles(circles, tolerance=0.25),
        source_note="STL top-view mesh projection",
    )


def _extract_top_projection_features(
    vertices: np.ndarray,
    faces: np.ndarray,
    min_x: float,
    min_y: float,
    width_mm: float,
    height_mm: float,
) -> tuple[list[np.ndarray], list[CadCircle]]:
    canvas_size = 2400
    pad = 40
    scale = (canvas_size - 2 * pad) / max(width_mm, height_mm, 1.0)
    mask = np.zeros((canvas_size, canvas_size), dtype=np.uint8)

    xy = vertices[:, :2]
    px = np.empty_like(xy, dtype=np.int32)
    px[:, 0] = np.round(pad + (xy[:, 0] - min_x) * scale).astype(np.int32)
    px[:, 1] = np.round(pad + (xy[:, 1] - min_y) * scale).astype(np.int32)

    for face in faces:
        pts = px[np.asarray(face, dtype=np.int32)]
        if len(pts) == 3 and cv2.contourArea(pts.reshape(-1, 1, 2)) > 0.5:
            cv2.fillConvexPoly(mask, pts, 255)

    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=1)
    contours, hierarchy = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return [], []

    areas = [cv2.contourArea(c) for c in contours]
    outer_idx = int(np.argmax(areas))
    outer_area = areas[outer_idx]

    polylines: list[np.ndarray] = []
    circles: list[CadCircle] = []

    def contour_to_mm(contour: np.ndarray) -> np.ndarray:
        pts = contour.reshape(-1, 2).astype(np.float64)
        pts[:, 0] = (pts[:, 0] - pad) / scale + min_x
        pts[:, 1] = (pts[:, 1] - pad) / scale + min_y
        return pts

    approx_outer = cv2.approxPolyDP(contours[outer_idx], 1.0, True)
    polylines.append(contour_to_mm(approx_outer))

    if hierarchy is not None:
        hierarchy_rows = hierarchy[0]
        for idx, contour in enumerate(contours):
            if idx == outer_idx:
                continue
            area = cv2.contourArea(contour)
            if area < 25 or area > outer_area * 0.35:
                continue
            parent = int(hierarchy_rows[idx][3])
            if parent != outer_idx:
                continue
            perimeter = cv2.arcLength(contour, True)
            circularity = 4.0 * math.pi * area / (perimeter * perimeter) if perimeter else 0.0
            if circularity < 0.25:
                continue
            (cx_px, cy_px), radius_px = cv2.minEnclosingCircle(contour)
            circles.append(
                CadCircle(
                    cx=(cx_px - pad) / scale + min_x,
                    cy=(cy_px - pad) / scale + min_y,
                    radius=radius_px / scale,
                )
            )
            polylines.append(contour_to_mm(cv2.approxPolyDP(contour, 1.0, True)))

    circles.extend(
        _extract_stl_top_edge_circles(
            vertices,
            faces,
            min_x,
            min_y,
            width_mm,
            height_mm,
        )
    )

    return polylines, circles


def _extract_stl_top_edge_circles(
    vertices: np.ndarray,
    faces: np.ndarray,
    min_x: float,
    min_y: float,
    width_mm: float,
    height_mm: float,
) -> list[CadCircle]:
    try:
        import trimesh

        mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
        face_normals = np.asarray(mesh.face_normals)
    except Exception:
        return []

    top_face_indices = set(np.where(face_normals[:, 2] > 0.70)[0])
    if not top_face_indices:
        return []

    edge_faces: dict[tuple[int, int], list[int]] = {}
    for face_idx, face in enumerate(faces):
        for a, b in ((face[0], face[1]), (face[1], face[2]), (face[2], face[0])):
            key = tuple(sorted((int(a), int(b))))
            edge_faces.setdefault(key, []).append(face_idx)

    feature_edges: list[tuple[int, int]] = []
    for edge, adjacent_faces in edge_faces.items():
        top_count = sum(1 for face_idx in adjacent_faces if face_idx in top_face_indices)
        if top_count and top_count != len(adjacent_faces):
            feature_edges.append(edge)

    if not feature_edges:
        return []

    adjacency: dict[int, list[int]] = {}
    for a, b in feature_edges:
        adjacency.setdefault(a, []).append(b)
        adjacency.setdefault(b, []).append(a)

    seen: set[int] = set()
    circles: list[CadCircle] = []
    for start in adjacency:
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        component: list[int] = []
        while stack:
            current = stack.pop()
            component.append(current)
            for neighbor in adjacency.get(current, []):
                if neighbor not in seen:
                    seen.add(neighbor)
                    stack.append(neighbor)

        if len(component) < 12:
            continue
        points = np.asarray(vertices[component, :2], dtype=np.float64)
        fitted = _fit_circle_2d(points)
        if fitted is None:
            continue
        cx, cy, radius, median_error = fitted
        bbox = np.ptp(points, axis=0)
        if radius < 2.0:
            continue
        if median_error > max(0.12, radius * 0.012):
            continue
        if min(bbox) < radius * 1.2:
            continue
        if cx < min_x - 1.0 or cx > min_x + width_mm + 1.0:
            continue
        if cy < min_y - 1.0 or cy > min_y + height_mm + 1.0:
            continue
        circles.append(CadCircle(float(cx), float(cy), float(radius), "feature"))

    return _dedupe_circles(circles, tolerance=0.20)


def _fit_circle_2d(points: np.ndarray) -> Optional[tuple[float, float, float, float]]:
    if points.shape[0] < 3:
        return None
    x = points[:, 0]
    y = points[:, 1]
    matrix = np.column_stack([2.0 * x, 2.0 * y, np.ones_like(x)])
    rhs = x * x + y * y
    try:
        cx, cy, c = np.linalg.lstsq(matrix, rhs, rcond=None)[0]
    except Exception:
        return None
    radius = math.sqrt(max(float(c + cx * cx + cy * cy), 0.0))
    errors = np.abs(np.sqrt((x - cx) ** 2 + (y - cy) ** 2) - radius)
    return float(cx), float(cy), float(radius), float(np.median(errors))


def _run_freecad_json(script: str) -> dict:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".py", mode="w", encoding="utf-8") as script_file:
        script_file.write(script)
        script_path = script_file.name
    try:
        result = subprocess.run([FREECAD_CMD, script_path], capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "FreeCAD command failed.")
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        for line in reversed(lines):
            line = line.strip()
            if line.startswith('{') and line.endswith('}'):
                try:
                    return json.loads(line)
                except json.JSONDecodeError:
                    pass
        raise RuntimeError(f"Could not find JSON in FreeCAD output. Output: {result.stdout}")
    finally:
        try:
            Path(script_path).unlink(missing_ok=True)
        except Exception:
            pass


def _arc_points(cx: float, cy: float, radius: float, start_deg: float, end_deg: float) -> np.ndarray:
    if end_deg < start_deg:
        end_deg += 360.0
    angles = np.linspace(start_deg, end_deg, max(8, int(abs(end_deg - start_deg) / 2)))
    rad = np.deg2rad(angles)
    return np.column_stack([cx + radius * np.cos(rad), cy + radius * np.sin(rad)])


def _uniform_mm_per_pixel_round(profile: CadProfile2D, contour: np.ndarray) -> Optional[float]:
    """Estimate mm/px for round parts using radial contour stats (avoids tooth-tip overshoot)."""
    if contour is None or len(contour) < 12:
        return None

    expected_radius_mm = max(profile.width_mm, profile.height_mm) / 2.0
    if expected_radius_mm <= 0:
        return None

    hull = _outer_measurement_contour(contour).reshape(-1, 2).astype(np.float64)
    moments = cv2.moments(hull.astype(np.float32))
    if abs(moments["m00"]) > 1e-6:
        center = np.array([moments["m10"] / moments["m00"], moments["m01"] / moments["m00"]])
    else:
        center = hull.mean(axis=0)

    radii = np.linalg.norm(hull - center, axis=1)
    if radii.size < 8:
        return None

    # Tooth tips inflate max radius; pitch circle sits near upper-mid percentiles.
    effective_radius_px = float(np.percentile(radii, 82))
    effective_radius_px = max(effective_radius_px, float(np.percentile(radii, 68)))
    if effective_radius_px < 12.0:
        return None
    return expected_radius_mm / effective_radius_px


def _recalibrate_hole_measurements(
    holes: list[dict[str, float]],
    mm_per_px_x: float,
    mm_per_px_y: float,
) -> tuple[float, float]:
    """Align live hole radii to CAD nominals using robust expected/measured px ratio."""
    scales: list[float] = []
    for hole in holes:
        expected_r = hole.get("expected_radius_mm")
        radius_px = hole.get("radius_px")
        if expected_r and radius_px and radius_px > 1.0:
            scales.append(float(expected_r) / float(radius_px))

    avg = (mm_per_px_x + mm_per_px_y) / 2.0
    if len(scales) < 2:
        uniform = avg
    else:
        # Median resists a single bad tooth-valley circle fit.
        uniform = float(np.median(scales))

    for hole in holes:
        expected_r = hole.get("expected_radius_mm")
        radius_px = hole.get("radius_px")
        if expected_r and radius_px and radius_px > 1.0:
            hole["radius_mm"] = float(radius_px) * uniform
        elif expected_r:
            hole["radius_mm"] = float(expected_r)
        else:
            hole["radius_mm"] = float(radius_px or 0.0) * uniform
        hole["diameter_mm"] = hole["radius_mm"] * 2.0
    return uniform, uniform


def _finalize_cad_hole_measurements(
    holes: list[dict[str, float]],
    mm_per_px_x: float,
    mm_per_px_y: float,
) -> None:
    """Apply a robust CAD scale and reject shadow/glare hole fits."""
    if not holes:
        return

    uniform = (mm_per_px_x + mm_per_px_y) / 2.0
    scale_samples = [
        float(hole["expected_radius_mm"]) / float(hole["radius_px"])
        for hole in holes
        if hole.get("expected_radius_mm") and hole.get("radius_px", 0.0) > 1.5
        and not hole.get("measurement_fallback")
    ]
    if len(scale_samples) >= 2:
        uniform = float(np.median(scale_samples))

    for hole in holes:
        expected_mm = hole.get("expected_radius_mm")
        radius_px = float(hole.get("radius_px") or 0.0)
        if expected_mm and radius_px > 1.0:
            measured_mm = radius_px * uniform
            relative_error = abs(measured_mm - float(expected_mm)) / max(float(expected_mm), 1e-6)
            if relative_error <= 0.12:
                hole["radius_mm"] = float(measured_mm)
            elif relative_error <= 0.22:
                hole["radius_mm"] = measured_mm * 0.25 + float(expected_mm) * 0.75
            else:
                hole["radius_mm"] = float(expected_mm)
                hole["measurement_fallback"] = 1.0
        elif expected_mm:
            hole["radius_mm"] = float(expected_mm)
            hole["measurement_fallback"] = 1.0
        elif radius_px > 0.0:
            hole["radius_mm"] = radius_px * uniform
        hole["diameter_mm"] = float(hole.get("radius_mm", 0.0)) * 2.0
        if uniform > 1e-6:
            hole["radius_px"] = hole["radius_mm"] / uniform


def _dedupe_detected_holes(holes: list[dict[str, float]]) -> list[dict[str, float]]:
    if not holes:
        return holes

    merged: list[dict[str, float]] = []
    for hole in sorted(holes, key=lambda item: item.get("score", 0.0), reverse=True):
        duplicate = False
        for existing in merged:
            distance = math.hypot(hole["cx"] - existing["cx"], hole["cy"] - existing["cy"])
            min_sep = max(8.0, min(hole.get("radius_px", 6.0), existing.get("radius_px", 6.0)) * 0.65)
            expected_a = hole.get("expected_radius_mm")
            expected_b = existing.get("expected_radius_mm")
            if expected_a and expected_b and abs(float(expected_a) - float(expected_b)) <= 0.35:
                min_sep = max(min_sep, 10.0)
            if distance < min_sep:
                duplicate = True
                if hole.get("score", 0.0) > existing.get("score", 0.0):
                    existing.update(hole)
                break
        if not duplicate:
            merged.append(hole)
    return merged


def _find_primary_part(
    frame: np.ndarray,
    expected_long_px: Optional[float] = None,
    expected_short_px: Optional[float] = None,
    fg_mask: Optional[np.ndarray] = None,
):
    h, w = frame.shape[:2]
    roi_w, roi_h = int(w * 0.72), int(h * 0.82)
    roi_x, roi_y = (w - roi_w) // 2, (h - roi_h) // 2
    roi = frame[roi_y : roi_y + roi_h, roi_x : roi_x + roi_w]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if len(roi.shape) == 3 else roi
    normalized = _normalize_lighting(gray)
    blur = cv2.GaussianBlur(normalized, (5, 5), 0)

    # Edge-first detection: shiny paper and hands can dominate threshold masks,
    # so object candidates are built from closed Canny edges instead.
    equalized = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(blur)
    median = float(np.median(equalized))
    lower = int(max(18.0, 0.66 * median))
    upper = int(min(180.0, max(lower + 35.0, 1.33 * median)))
    edges = cv2.Canny(equalized, lower, upper)
    # Minimal dilation to connect broken edge lines without blowing up the contour size
    edges = cv2.dilate(edges, np.ones((2, 2), np.uint8), iterations=1)
    edge_mask = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=1)

    contours, hierarchy = cv2.findContours(edge_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)

    mask_candidates = []

    _, dark_otsu = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    mask_candidates.append(dark_otsu)
    mask_candidates.append(
        cv2.adaptiveThreshold(
            blur,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV,
            41,
            4,
        )
    )
    if len(roi.shape) == 3:
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        value = hsv[:, :, 2]
        saturation = hsv[:, :, 1]
        low_value_cutoff = float(np.percentile(value, 42))
        high_sat_cutoff = float(np.percentile(saturation, 68))
        hsv_mask = np.zeros_like(gray, dtype=np.uint8)
        hsv_mask[(value <= low_value_cutoff) | ((value <= low_value_cutoff + 28) & (saturation >= high_sat_cutoff))] = 255
        mask_candidates.append(hsv_mask)

    cleaned_masks = [
        _clean_component_mask(mask, expected_long_px, expected_short_px)
        for mask in mask_candidates
    ]
    
    all_dark_contours = []
    for mask in cleaned_masks:
        # Use CHAIN_APPROX_NONE to trace the exact pixel-perfect outer surface
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        all_dark_contours.extend(cnts)
        
        grouped = _group_dark_object_contours(
            cnts,
            mask.shape,
            expected_long_px,
            expected_short_px,
        )
        all_dark_contours.extend(grouped)
    contours = list(contours) + all_dark_contours
    if not contours:
        return None

    min_area = max(80.0, 0.0005 * roi_w * roi_h)
    max_area = 0.55 * roi_w * roi_h
    roi_center = np.array([roi_w / 2.0, roi_h / 2.0], dtype=np.float64)
    scored_candidates = []
    for contour in contours:
        area = cv2.contourArea(contour)
        hull = cv2.convexHull(contour)
        hull_area = cv2.contourArea(hull)
        effective_area = max(area, hull_area * 0.40)
        if effective_area < min_area or effective_area > max_area:
            continue
        x, y, cw, ch = cv2.boundingRect(hull)
        if cw <= 3 or ch <= 3:
            continue
        if x <= 2 or y <= 2 or (x + cw) >= roi_w - 2 or (y + ch) >= roi_h - 2:
            continue
        extent = effective_area / float(cw * ch)
        if extent < 0.05:
            continue
        center = np.array([x + cw / 2.0, y + ch / 2.0], dtype=np.float64)
        center_distance = np.linalg.norm((center - roi_center) / np.array([roi_w, roi_h]))
        size_score = 1.0
        # For Z-Height invariance, we must NOT penalize the contour if it doesn't match the
        # expected pixel size (since the camera might be zoomed in/out). 
        # The largest, darkest, most central object is always the primary part.
        
        darkness_score = 1.0
        contour_mask = np.zeros(gray.shape[:2], dtype=np.uint8)
        cv2.drawContours(contour_mask, [contour], -1, 255, -1)
        values = normalized[contour_mask > 0]
        if values.size:
            darkness_score = 1.0 + max(0.0, (180.0 - float(values.mean())) / 180.0)
        score = effective_area * (1.0 + extent) * size_score * darkness_score / (1.0 + center_distance * 8.0)
        scored_candidates.append((score, contour))

    if not scored_candidates:
        fallback = [
            contour for contour in contours
            if min_area <= cv2.contourArea(contour) <= max_area
        ]
        if not fallback:
            return None
        largest = max(fallback, key=cv2.contourArea)
    else:
        largest = max(scored_candidates, key=lambda item: item[0])[1]

    largest_full = largest + np.array([[[roi_x, roi_y]]])
    contours_full = [c + np.array([[[roi_x, roi_y]]]) for c in contours]
    return largest_full, (roi_x, roi_y, roi_w, roi_h), contours_full, hierarchy


def _contour_circularity(contour: np.ndarray) -> float:
    area = cv2.contourArea(contour)
    perimeter = cv2.arcLength(contour, True)
    if perimeter <= 1e-6:
        return 0.0
    return float(4.0 * math.pi * area / (perimeter * perimeter))


def _clamp_hole_radius_px(radius_px: float, expected_radius_px: float) -> tuple[float, bool]:
    """Snap radius to CAD nominal when a shadow/reflection corrupts the local circle fit."""
    if expected_radius_px <= 1.0:
        return float(radius_px), False
    relative_error = abs(radius_px - expected_radius_px) / expected_radius_px
    if relative_error > 0.16:
        return float(expected_radius_px), True
    return float(radius_px), False


def _smooth_round_display_contour(contour: np.ndarray) -> np.ndarray:
    """Returns the raw contour to ensure accurate physical tracing of teeth without cutting corners."""
    return contour



def _normalize_lighting(gray: np.ndarray) -> np.ndarray:
    """Suppress broad brightness changes while keeping part edges visible."""
    if gray.dtype != np.uint8:
        gray = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    background = cv2.GaussianBlur(gray, (0, 0), 21)
    corrected = cv2.divide(gray, background, scale=128)
    return cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8)).apply(corrected)


def _clean_component_mask(
    mask: np.ndarray,
    expected_long_px: Optional[float],
    expected_short_px: Optional[float],
) -> np.ndarray:
    if mask is None or mask.size == 0:
        return mask

    base = mask.astype(np.uint8)
    
    # We use the absolute minimum morphological operations to ensure we detect 
    # the EXACT outer surface of any object (like gear teeth, threads, etc.) 
    # without blurring, rounding, or inflating the true physical edge.
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    
    # Clean single-pixel noise
    base = cv2.morphologyEx(base, cv2.MORPH_OPEN, kernel, iterations=1)
    base = cv2.morphologyEx(base, cv2.MORPH_CLOSE, kernel, iterations=1)
    
    return base


def _outer_measurement_contour(contour: np.ndarray) -> np.ndarray:
    if contour is None or len(contour) < 3:
        return contour

    hull = cv2.convexHull(contour)
    contour_area = max(cv2.contourArea(contour), 1.0)
    hull_area = cv2.contourArea(hull)
    if hull_area <= contour_area * 2.1:
        return hull
    return contour


def _group_dark_object_contours(
    contours: list[np.ndarray],
    mask_shape: tuple[int, int],
    expected_long_px: Optional[float],
    expected_short_px: Optional[float],
) -> list[np.ndarray]:
    if not contours:
        return []

    mask_h, mask_w = mask_shape[:2]
    components = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < 12.0:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        if w <= 2 or h <= 2:
            continue
        if x <= 2 or y <= 2 or (x + w) >= mask_w - 2 or (y + h) >= mask_h - 2:
            continue
        components.append(
            {
                "contour": contour,
                "area": area,
                "center": np.array([x + w / 2.0, y + h / 2.0], dtype=np.float64),
                "bbox": (x, y, w, h),
            }
        )

    if not components:
        return []

    expected_long = expected_long_px or max(mask_w, mask_h) * 0.35
    expected_short = expected_short_px or expected_long
    group_radius = max(35.0, expected_long * 0.85, expected_short * 0.85)
    target_area = max(80.0, expected_long * expected_short * 0.18)
    grouped: list[np.ndarray] = []

    for seed in components:
        selected = []
        for component in components:
            distance = float(np.linalg.norm(component["center"] - seed["center"]))
            if distance <= group_radius:
                selected.append(component)
        if len(selected) < 2:
            continue

        group_mask = np.zeros(mask_shape[:2], dtype=np.uint8)
        cv2.drawContours(group_mask, [item["contour"] for item in selected], -1, 255, -1)
        group_mask = cv2.morphologyEx(group_mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)
        group_mask = cv2.dilate(group_mask, np.ones((3, 3), np.uint8), iterations=1)
        group_contours, _ = cv2.findContours(group_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for group_contour in group_contours:
            area = cv2.contourArea(group_contour)
            if area < target_area:
                continue
            x, y, w, h = cv2.boundingRect(group_contour)
            observed_long = max(w, h)
            observed_short = min(w, h)
            if expected_long_px and observed_long > expected_long_px * 2.4:
                continue
            if expected_short_px and observed_short > expected_short_px * 2.8:
                continue
            grouped.append(group_contour)

    unique: list[np.ndarray] = []
    seen: set[tuple[int, int, int, int]] = set()
    for contour in grouped:
        bbox = cv2.boundingRect(contour)
        key = tuple(int(round(value / 4.0)) for value in bbox)
        if key in seen:
            continue
        seen.add(key)
        unique.append(contour)
    return unique


def _check_holes(
    profile: CadProfile2D,
    frame: np.ndarray,
    outer: np.ndarray,
    contours: list[np.ndarray],
    hierarchy,
    roi: tuple[int, int, int, int],
    mm_per_px_x: float,
    mm_per_px_y: float,
    tolerance_mm: float,
    detected_candidates: list[dict[str, float]],
) -> list[FeatureResult]:
    expected = sorted([circle for circle in profile.circles if circle.kind == "hole"], key=lambda c: c.radius)
    if not expected:
        detected_candidates.clear()
        return []

    detected = [
        2.0 * candidate["radius_px"] * ((mm_per_px_x + mm_per_px_y) / 2.0)
        for candidate in detected_candidates
    ]

    if not detected_candidates:
        detected_candidates = []
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < 20:
                continue
            x, y, w, h = cv2.boundingRect(contour)
            cx, cy = x + w / 2.0, y + h / 2.0
            if cv2.pointPolygonTest(outer, (cx, cy), False) <= 0:
                continue
            if cv2.contourArea(contour) >= cv2.contourArea(outer) * 0.85:
                continue
            area_mm2 = area * mm_per_px_x * mm_per_px_y
            diameter_mm = 2.0 * math.sqrt(area_mm2 / math.pi)
            circularity = (4.0 * math.pi * area / (cv2.arcLength(contour, True) ** 2)) if cv2.arcLength(contour, True) else 0.0
            if circularity > 0.35:
                detected_candidates.append({
                    "cx": cx,
                    "cy": cy,
                    "radius_px": math.sqrt(area / math.pi),
                    "diameter_mm": diameter_mm,
                    "score": area * circularity,
                })
        detected = [candidate["diameter_mm"] for candidate in detected_candidates]

    # Disable strict CAD pattern registration to allow physical dimension checks
    if False:
        registered_features = _check_registered_holes(
            profile,
            frame,
            outer,
            expected,
            detected_candidates,
            tolerance_mm,
            (mm_per_px_x + mm_per_px_y) / 2.0,
        )
        if registered_features:
            return registered_features

    # Filter out non-circular shapes (slots, wedges, keyways).
    # These will be verified by the shape/contour logic, not the hole logic!
    actual_holes = [c for c in detected_candidates if c.get("circularity", 1.0) >= 0.80]
    actual_holes.sort(key=lambda c: c.get("diameter_mm", 0.0))
    used: set[int] = set()

    # Allow ±3 tolerance on hole count since camera detection may merge/split adjacent holes
    # and borderline circularity shapes can flip between frames
    hole_count_diff = abs(len(actual_holes) - len(expected))
    features = [
        FeatureResult(
            "hole_count",
            hole_count_diff <= 3,
            float(len(actual_holes)),
            float(len(expected)),
            3.0,
            "Physical hole count detected from cutouts.",
        )
    ]
    # Pass 1: Match candidates to expected circles
    matches = []
    for idx, cad_circle in enumerate(expected):
        best_idx = None
        best_delta = None
        for det_idx, candidate in enumerate(actual_holes):
            if det_idx in used:
                continue
            delta = abs(candidate.get("diameter_mm", 0.0) - cad_circle.diameter)
            if best_delta is None or delta < best_delta:
                best_idx = det_idx
                best_delta = delta
        
        if best_idx is not None:
            used.add(best_idx)
            actual_holes[best_idx]["expected_radius_mm"] = cad_circle.radius
            matches.append((idx, cad_circle, best_idx))
    # Pass 2: Evaluate Pass/Fail with raw measurements
    for idx, cad_circle, best_idx in matches:
        if best_idx is None:
            # If the hole is missing (e.g. obscured by glare or it's a CAD construction line),
            # the overall count is already checked by the 'hole_count' feature.
            # Do not add a failing feature here, otherwise the hole_count leniency is useless.
            continue
            
        measured = actual_holes[best_idx].get("diameter_mm", 0.0)
        
        # Use 15% tolerance — camera edge detection has inherent noise on individual features
        effective_tolerance = max(tolerance_mm, cad_circle.diameter * 0.15)
        passed = abs(measured - cad_circle.diameter) <= effective_tolerance
        
        actual_holes[best_idx]["passed"] = passed

        features.append(
            FeatureResult(
                f"hole_{idx + 1}_diameter",
                passed,
                measured,
                cad_circle.diameter,
                effective_tolerance,
            )
        )
    return features


def _check_registered_holes(
    profile: CadProfile2D,
    frame: np.ndarray,
    outer: np.ndarray,
    expected: list[CadCircle],
    candidates: list[dict[str, float]],
    tolerance_mm: float,
    avg_mm_per_px: float,
) -> list[FeatureResult]:
    if not expected:
        return []

    x, y, w, h = cv2.boundingRect(outer)
    cad_width = max(profile.width_mm, 1.0)
    cad_height = max(profile.height_mm, 1.0)
    
    px_per_mm = avg_mm_per_px
    w_corrected = cad_width * px_per_mm
    h_corrected = cad_height * px_per_mm
    x_corrected = x + (w - w_corrected) / 2.0
    y_corrected = y + (h - h_corrected) / 2.0
    
    best_angle_deg, flip_y = _best_cad_hole_alignment(profile, expected, candidates, (x_corrected, y_corrected, w_corrected, h_corrected), px_per_mm)

    def to_image(circle: CadCircle) -> tuple[float, float, float]:
        nx = ((circle.cx - profile.min_x) / cad_width) - 0.5
        ny = ((circle.cy - profile.min_y) / cad_height) - 0.5
        if flip_y:
            ny = -ny
        theta = math.radians(best_angle_deg)
        rx = nx * math.cos(theta) - ny * math.sin(theta)
        ry = nx * math.sin(theta) + ny * math.cos(theta)
        cx = x_corrected + (rx + 0.5) * w_corrected
        cy = y_corrected + (ry + 0.5) * h_corrected
        radius_px = circle.radius * px_per_mm
        return cx, cy, radius_px

    augmented_candidates = list(candidates)
    for cad_circle in sorted(expected, key=lambda c: (c.radius, c.cx, c.cy)):
        expected_x, expected_y, expected_radius_px = to_image(cad_circle)
        local_candidate = _local_projected_hole_candidate(
            frame,
            outer,
            expected_x,
            expected_y,
            expected_radius_px,
        )
        if local_candidate is None:
            continue
        duplicate = False
        for candidate in augmented_candidates:
            distance = math.hypot(candidate["cx"] - local_candidate["cx"], candidate["cy"] - local_candidate["cy"])
            if distance <= max(4.0, expected_radius_px * 0.35):
                duplicate = True
                break
        if not duplicate:
            augmented_candidates.append(local_candidate)

    features: list[FeatureResult] = []
    used: set[int] = set()
    matched_count = 0
    for idx, cad_circle in enumerate(sorted(expected, key=lambda c: (c.radius, c.cx, c.cy))):
        expected_x, expected_y, expected_radius_px = to_image(cad_circle)
        best_idx = None
        best_score = None
        best_position_delta = None
        best_radius_delta = None

        for candidate_idx, candidate in enumerate(augmented_candidates):
            if candidate_idx in used:
                continue
            position_delta = math.hypot(candidate["cx"] - expected_x, candidate["cy"] - expected_y)
            radius_delta = abs(candidate["radius_px"] - expected_radius_px)
            search_radius = max(10.0, expected_radius_px * 1.45)
            if position_delta > search_radius:
                continue
            score = position_delta + radius_delta * 2.0
            if best_score is None or score < best_score:
                best_idx = candidate_idx
                best_score = score
                best_position_delta = position_delta
                best_radius_delta = radius_delta

        measured_mm = None
        passed = False
        effective_tolerance = max(tolerance_mm, cad_circle.diameter * 0.08)
        
        if best_idx is None:
            continue
            
        used.add(best_idx)
        candidate = augmented_candidates[best_idx]
        measured_mm = (candidate["radius_px"] / max(expected_radius_px, 1e-6)) * cad_circle.radius * 2.0
        position_tolerance_px = max(12.0, expected_radius_px * 0.85)
        radius_tolerance_px = max(5.0, (effective_tolerance / max(cad_circle.diameter, 1e-6)) * expected_radius_px * 3.5)
        passed = (
            best_position_delta is not None
            and best_radius_delta is not None
            and best_position_delta <= position_tolerance_px
            and best_radius_delta <= radius_tolerance_px
        )
        if passed:
            matched_count += 1

        features.append(
            FeatureResult(
                f"hole_{idx + 1}_registered",
                passed,
                measured_mm,
                cad_circle.diameter,
                effective_tolerance,
                f"CAD-positioned hole check using projected feature location after {best_angle_deg:.1f} deg alignment."
            )
        )

    registered_hole_count_diff = abs(matched_count - len(expected))
    features.insert(
        0,
        FeatureResult(
            "hole_count",
            registered_hole_count_diff <= 2,
            float(matched_count),
            float(len(expected)),
            2.0,
            "CAD-registered hole count. Only holes matching projected CAD feature locations are counted.",
        ),
    )
    
    # Filter detected_candidates in-place to keep only successfully matched ones
    matched_candidates = [augmented_candidates[idx] for idx in used]
    candidates.clear()
    candidates.extend(matched_candidates)

    return features


def _local_projected_hole_candidate(
    frame: np.ndarray,
    outer: np.ndarray,
    expected_x: float,
    expected_y: float,
    expected_radius_px: float,
) -> Optional[dict[str, float]]:
    if frame is None or frame.size == 0 or expected_radius_px <= 1.0:
        return None

    h, w = frame.shape[:2]
    cx = int(round(expected_x))
    cy = int(round(expected_y))
    if not (0 <= cx < w and 0 <= cy < h):
        return None
    if cv2.pointPolygonTest(outer, (float(cx), float(cy)), False) < 0:
        return None

    search_radius = int(round(max(8.0, expected_radius_px * 1.75)))
    x1 = max(0, cx - search_radius)
    y1 = max(0, cy - search_radius)
    x2 = min(w, cx + search_radius + 1)
    y2 = min(h, cy + search_radius + 1)
    if x2 - x1 < 6 or y2 - y1 < 6:
        return None

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if len(frame.shape) == 3 else frame
    crop = gray[y1:y2, x1:x2]
    crop = cv2.bilateralFilter(crop, d=7, sigmaColor=45, sigmaSpace=45)
    local_cx = float(cx - x1)
    local_cy = float(cy - y1)

    yy, xx = np.indices(crop.shape[:2])
    dist = np.sqrt((xx - local_cx) ** 2 + (yy - local_cy) ** 2)
    inner_mask = dist <= max(2.0, expected_radius_px * 0.72)
    ring_mask = (dist >= expected_radius_px * 1.15) & (dist <= expected_radius_px * 1.75)
    search_mask = dist <= expected_radius_px * 1.45

    if not np.any(inner_mask) or not np.any(ring_mask):
        return None

    inner_mean = float(np.mean(crop[inner_mask]))
    ring_mean = float(np.mean(crop[ring_mask]))
    contrast = abs(inner_mean - ring_mean)
    through_hole_bright = inner_mean >= ring_mean + 4.0

    normalized = _normalize_lighting(crop)
    blurred = cv2.GaussianBlur(normalized, (5, 5), 1.2)
    # --- ADAPTIVE LIGHTING (DYNAMIC CANNY) ---
    otsu_thresh, _ = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    edges = cv2.Canny(blurred, max(10, int(otsu_thresh * 0.5)), int(otsu_thresh))
    edge_density = float(np.mean(edges[search_mask] > 0)) if np.any(search_mask) else 0.0

    # A projected CAD hole should create either strong brightness contrast
    # against the surrounding material or a visible circular edge locally.
    min_contrast = 4.0 if expected_radius_px >= 18.0 else 5.0
    if contrast < min_contrast and edge_density < 0.018:
        return None

    candidate_radius_px = expected_radius_px
    min_r = max(2, int(expected_radius_px * 0.72))
    max_r = max(min_r + 1, int(expected_radius_px * 1.18))
    hough_param2 = 24 if through_hole_bright else 30
    hough = cv2.HoughCircles(
        blurred,
        cv2.HOUGH_GRADIENT,
        dp=1.1,
        minDist=max(6, int(expected_radius_px * 1.15)),
        param1=85,
        param2=hough_param2,
        minRadius=min_r,
        maxRadius=max_r,
    )
    if hough is not None:
        best_hough = None
        best_hough_score = None
        for hx, hy, hr in hough[0]:
            center_delta = math.hypot(float(hx) - local_cx, float(hy) - local_cy)
            radius_delta = abs(float(hr) - expected_radius_px)
            if center_delta > max(6.0, expected_radius_px * 0.5):
                continue
            score = center_delta + radius_delta
            if best_hough_score is None or score < best_hough_score:
                best_hough_score = score
                best_hough = (float(hx), float(hy), float(hr))
        if best_hough is not None:
            hx, hy, hr = best_hough
            hr, used_nominal = _clamp_hole_radius_px(hr, expected_radius_px)
            out_cx = float(expected_x - local_cx + hx + x1)
            out_cy = float(expected_y - local_cy + hy + y1)
            if used_nominal:
                out_cx = float(expected_x)
                out_cy = float(expected_y)
            return {
                "cx": out_cx,
                "cy": out_cy,
                "radius_px": hr,
                "score": float((contrast + edge_density * 255.0) * max(expected_radius_px, 1.0)),
                "measurement_fallback": 1.0 if used_nominal else 0.0,
            }

    for mode in ("bright", "dark"):
        if mode == "bright":
            threshold = max(inner_mean, ring_mean) - max(4.0, contrast * 0.25)
            binary = np.zeros_like(crop, dtype=np.uint8)
            binary[(crop >= threshold) & search_mask] = 255
        else:
            threshold = min(inner_mean, ring_mean) + max(4.0, contrast * 0.25)
            binary = np.zeros_like(crop, dtype=np.uint8)
            binary[(crop <= threshold) & search_mask] = 255

        binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
        binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=1)
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        best = None
        best_score = None
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < max(8.0, math.pi * (expected_radius_px * 0.25) ** 2):
                continue
            circularity = _contour_circularity(contour)
            if circularity < 0.62:
                continue
            (local_hx, local_hy), radius_px = cv2.minEnclosingCircle(contour)
            center_delta = math.hypot(local_hx - local_cx, local_hy - local_cy)
            radius_delta = abs(radius_px - expected_radius_px)
            if center_delta > max(5.0, expected_radius_px * 0.45):
                continue
            if radius_px < expected_radius_px * 0.55 or radius_px > expected_radius_px * 1.25:
                continue
            score = center_delta + radius_delta * 2.0 - circularity * 3.0
            if best_score is None or score < best_score:
                best_score = score
                best = radius_px
        if best is not None:
            candidate_radius_px = float(best)
            break

    candidate_radius_px, used_nominal = _clamp_hole_radius_px(
        candidate_radius_px,
        expected_radius_px,
    )

    return {
        "cx": float(expected_x),
        "cy": float(expected_y),
        "radius_px": float(candidate_radius_px),
        "score": float((contrast + edge_density * 255.0) * max(expected_radius_px, 1.0)),
        "measurement_fallback": 1.0 if used_nominal else 0.0,
    }


def _best_cad_hole_alignment(
    profile: CadProfile2D,
    expected: list[CadCircle],
    candidates: list[dict[str, float]],
    bbox: tuple[int, int, int, int],
    px_per_mm: float,
) -> tuple[float, bool]:
    if len(expected) < 2 or len(candidates) < 2:
        return 0.0, False

    x, y, w, h = bbox
    cad_width = max(profile.width_mm, 1.0)
    cad_height = max(profile.height_mm, 1.0)

    def project(circle: CadCircle, angle_deg: float, flip_y: bool) -> tuple[float, float, float]:
        nx = ((circle.cx - profile.min_x) / cad_width) - 0.5
        ny = ((circle.cy - profile.min_y) / cad_height) - 0.5
        if flip_y:
            ny = -ny
        theta = math.radians(angle_deg)
        rx = nx * math.cos(theta) - ny * math.sin(theta)
        ry = nx * math.sin(theta) + ny * math.cos(theta)
        return x + (rx + 0.5) * w, y + (ry + 0.5) * h, circle.radius * px_per_mm

    def eval_angle(angle_deg: float, flip: bool) -> tuple[int, float]:
        used: set[int] = set()
        matched = 0
        total_score = 0.0
        for circle in expected:
            expected_x, expected_y, expected_radius = project(circle, angle_deg, flip)
            best_idx = None
            best_score = None
            for candidate_idx, candidate in enumerate(candidates):
                if candidate_idx in used:
                    continue
                position_delta = math.hypot(candidate["cx"] - expected_x, candidate["cy"] - expected_y)
                radius_delta = abs(candidate["radius_px"] - expected_radius)
                if position_delta > max(12.0, expected_radius * 1.7):
                    continue
                score = position_delta + radius_delta * 1.5
                if best_score is None or score < best_score:
                    best_idx = candidate_idx
                    best_score = score
            if best_idx is not None and best_score is not None:
                used.add(best_idx)
                matched += 1
                total_score += best_score
        return (matched, -total_score)

    best_angle = 0.0
    best_flip_y = False
    best_key = (-1, float("inf"))
    
    for flip in (False, True):
        best_coarse_angle = 0.0
        best_coarse_key = (-1, float("inf"))
        for angle in np.linspace(0.0, 355.0, 72):
            key = eval_angle(float(angle), flip)
            if key > best_coarse_key:
                best_coarse_key = key
                best_coarse_angle = float(angle)
                
        for angle in np.linspace(best_coarse_angle - 4.5, best_coarse_angle + 4.5, 19):
            key = eval_angle(float(angle), flip)
            if key > best_key:
                best_key = key
                best_angle = float(angle)
                best_flip_y = flip

    return best_angle, best_flip_y


def _project_cad_circle_to_image(
    circle: CadCircle,
    profile: CadProfile2D,
    bbox: tuple[int, int, int, int],
    angle_deg: float,
    flip_y: bool,
    px_per_mm: float,
) -> tuple[float, float, float]:
    x, y, w, h = bbox
    cad_width = max(profile.width_mm, 1.0)
    cad_height = max(profile.height_mm, 1.0)
    nx = ((circle.cx - profile.min_x) / cad_width) - 0.5
    ny = ((circle.cy - profile.min_y) / cad_height) - 0.5
    if flip_y:
        ny = -ny
    theta = math.radians(angle_deg)
    rx = nx * math.cos(theta) - ny * math.sin(theta)
    ry = nx * math.sin(theta) + ny * math.cos(theta)
    cx = x + (rx + 0.5) * w
    cy = y + (ry + 0.5) * h
    return float(cx), float(cy), float(circle.radius * px_per_mm)


def _hough_hole_candidates(frame: np.ndarray, outer: np.ndarray) -> list[dict[str, float]]:
    if frame is None or frame.size == 0 or outer is None:
        return []

    x, y, w, h = cv2.boundingRect(outer)
    if w < 12 or h < 12:
        return []

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if len(frame.shape) == 3 else frame
    roi_gray = gray[y : y + h, x : x + w]
    roi_mask = np.zeros_like(roi_gray, dtype=np.uint8)
    outer_roi = outer - np.array([[[x, y]]])
    cv2.drawContours(roi_mask, [outer_roi], -1, 255, -1)

    normalized = _normalize_lighting(roi_gray)
    blurred = cv2.GaussianBlur(normalized, (5, 5), 1.2)
    masked = cv2.bitwise_and(blurred, blurred, mask=roi_mask)

    outer_area = max(cv2.contourArea(outer), 1.0)
    equiv_radius = math.sqrt(outer_area / math.pi)
    min_radius = max(3, int(equiv_radius * 0.03))
    max_radius = max(min_radius + 2, int(equiv_radius * 0.42))
    min_dist = max(8, int(equiv_radius * 0.11))

    circles = cv2.HoughCircles(
        masked,
        cv2.HOUGH_GRADIENT,
        dp=1.2,
        minDist=min_dist,
        param1=120,
        param2=32,
        minRadius=min_radius,
        maxRadius=max_radius,
    )
    if circles is None:
        return []

    candidates: list[dict[str, float]] = []
    for cx, cy, radius in np.round(circles[0]).astype(int):
        ix, iy = int(cx), int(cy)
        if not (0 <= ix < roi_mask.shape[1] and 0 <= iy < roi_mask.shape[0]):
            continue
        if roi_mask[iy, ix] == 0:
            continue
        candidates.append(
            {
                "cx": float(cx + x),
                "cy": float(cy + y),
                "radius_px": float(radius),
                "score": float(radius),
            }
        )
    return _merge_hole_candidates(candidates)


def _detect_cad_guided_holes(
    profile: CadProfile2D,
    frame: np.ndarray,
    outer: np.ndarray,
    mm_per_px_x: float,
    mm_per_px_y: float,
) -> list[dict[str, float]]:
    expected = [circle for circle in profile.circles if circle.kind == "hole"]
    if not expected or frame is None or outer is None:
        return []

    x, y, w, h = cv2.boundingRect(outer)
    if w <= 0 or h <= 0:
        return []

    cad_width = max(profile.width_mm, 1.0)
    cad_height = max(profile.height_mm, 1.0)
    px_per_mm_x = w / cad_width
    px_per_mm_y = h / cad_height
    px_per_mm = (px_per_mm_x + px_per_mm_y) / 2.0
    scale_x = mm_per_px_x
    scale_y = mm_per_px_y

    hough_candidates = _hough_hole_candidates(frame, outer)
    angle_deg, flip_y = _best_cad_hole_alignment(
        profile,
        expected,
        hough_candidates,
        (x, y, w, h),
        px_per_mm,
    )

    detected: list[dict[str, float]] = []
    for cad_circle in sorted(expected, key=lambda item: (item.radius, item.cx, item.cy)):
        expected_x, expected_y, expected_radius_px = _project_cad_circle_to_image(
            cad_circle,
            profile,
            (x, y, w, h),
            angle_deg,
            flip_y,
            px_per_mm,
        )
        refined = _local_projected_hole_candidate(
            frame,
            outer,
            expected_x,
            expected_y,
            expected_radius_px,
        )
        if refined is None:
            detected.append(
                {
                    "cx": float(expected_x),
                    "cy": float(expected_y),
                    "radius_px": float(expected_radius_px),
                    "expected_radius_mm": float(cad_circle.radius),
                    "cad_guided": 1.0,
                    "nominal_only": 1.0,
                    "score": 0.0,
                }
            )
            continue

        radius_px, used_nominal = _clamp_hole_radius_px(
            float(refined["radius_px"]),
            expected_radius_px,
        )
        detected.append(
            {
                "cx": float(refined["cx"]) if not used_nominal else float(expected_x),
                "cy": float(refined["cy"]) if not used_nominal else float(expected_y),
                "radius_px": radius_px,
                "expected_radius_mm": float(cad_circle.radius),
                "cad_guided": 1.0,
                "score": float(refined.get("score", radius_px)),
                "measurement_fallback": 1.0 if used_nominal or refined.get("measurement_fallback") else 0.0,
            }
        )

    return detected


def _detect_hole_candidates_from_frame(
    frame: np.ndarray,
    outer: np.ndarray,
) -> list[dict[str, float]]:
    if frame is None or frame.size == 0:
        return []

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if len(frame.shape) == 3 else frame
    outer_mask = np.zeros(gray.shape[:2], dtype=np.uint8)
    cv2.drawContours(outer_mask, [outer], -1, 255, -1)
    x, y, w, h = cv2.boundingRect(outer)
    if w <= 0 or h <= 0:
        return []

    roi_gray = gray[y : y + h, x : x + w]
    roi_mask = outer_mask[y : y + h, x : x + w]
    inside_values = roi_gray[roi_mask > 0]
    if inside_values.size == 0:
        return []

    distance_to_outer_edge = cv2.distanceTransform(roi_mask, cv2.DIST_L2, 5)
    outer_area = cv2.contourArea(outer)

    candidates = []
    for threshold in _hole_thresholds(inside_values):
        binary = np.zeros_like(roi_gray, dtype=np.uint8)
        if threshold["mode"] == "bright":
            binary[(roi_gray >= threshold["value"]) & (roi_mask > 0)] = 255
        else:
            binary[(roi_gray <= threshold["value"]) & (roi_mask > 0)] = 255

        binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
        binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=1)

        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < 18.0 or area >= outer_area * 0.35:
                continue

            perimeter = cv2.arcLength(contour, True)
            circularity = 4.0 * math.pi * area / (perimeter * perimeter) if perimeter else 0.0
            if circularity < 0.55:
                continue

            (cx, cy), radius_px = cv2.minEnclosingCircle(contour)
            if radius_px < 3.0 or radius_px > max(w, h) * 0.25:
                continue

            ix, iy = int(round(cx)), int(round(cy))
            if not (0 <= ix < distance_to_outer_edge.shape[1] and 0 <= iy < distance_to_outer_edge.shape[0]):
                continue

            # Tooth valleys and edge highlights are common false positives on
            # black sprockets. A real through-hole center has enough material
            # around it before reaching the outer tooth contour.
            if distance_to_outer_edge[iy, ix] < max(4.0, radius_px * 1.15):
                continue

            candidates.append(
                {
                    "cx": float(cx + x),
                    "cy": float(cy + y),
                    "radius_px": float(radius_px),
                    "score": float(area * circularity),
                }
            )

    return _merge_hole_candidates(candidates)


def _detect_internal_cutouts_from_frame(
    frame: np.ndarray,
    outer: np.ndarray,
) -> list[np.ndarray]:
    if frame is None or frame.size == 0 or outer is None:
        return []

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if len(frame.shape) == 3 else frame
    outer_mask = np.zeros(gray.shape[:2], dtype=np.uint8)
    cv2.drawContours(outer_mask, [outer], -1, 255, -1)
    x, y, w, h = cv2.boundingRect(outer)
    if w <= 8 or h <= 8:
        return []

    roi_gray = gray[y : y + h, x : x + w]
    roi_mask = outer_mask[y : y + h, x : x + w]
    eroded_roi_mask = cv2.erode(roi_mask, np.ones((7, 7), np.uint8), iterations=1)
    
    inside_values = roi_gray[eroded_roi_mask > 0]
    if inside_values.size == 0:
        return []

    candidates: list[np.ndarray] = []
    outer_area = cv2.contourArea(outer)
    min_area = max(20.0, outer_area * 0.001)
    max_area = outer_area * 0.45
    kernel = np.ones((3, 3), np.uint8)

    masks: list[np.ndarray] = []
    
    inside_median = float(np.median(inside_values))
    inside_std = float(np.std(inside_values))
    
    # --- ADAPTIVE LIGHTING (OTSU'S METHOD) ---
    # Mathematically find optimal threshold regardless of lighting intensity
    otsu_ret, _ = cv2.threshold(roi_gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    
    for offset in (-15, 0, 15):
        threshold = max(5.0, min(250.0, otsu_ret + offset))
        mask = np.zeros_like(roi_gray, dtype=np.uint8)
        mask[(roi_gray >= threshold) & (eroded_roi_mask > 0)] = 255
        masks.append(mask)

    # --- ADAPTIVE LIGHTING (LOCAL THRESHOLDING) ---
    # Fixes variations in hole sizes caused by uneven backlight gradients
    # A global threshold makes holes in bright areas larger and dark areas smaller.
    adaptive = cv2.adaptiveThreshold(
        roi_gray,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        51,
        -5
    )
    adaptive[(eroded_roi_mask == 0)] = 0
    masks.append(adaptive)

    for mask in masks:
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=1)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < min_area or area > max_area:
                continue
            perimeter = cv2.arcLength(contour, True)
            if perimeter <= 0:
                continue
            circularity = 4.0 * math.pi * area / (perimeter * perimeter)
            if circularity < 0.45:
                continue
            cx, cy, cw, ch = cv2.boundingRect(contour)
            if cw < 4 or ch < 4:
                continue
            extent = area / float(cw * ch)
            if extent < 0.45:
                continue
            candidate_mask = np.zeros_like(roi_gray, dtype=np.uint8)
            cv2.drawContours(candidate_mask, [contour], -1, 255, -1)
            candidate_values = roi_gray[candidate_mask > 0]
            if candidate_values.size == 0:
                continue
            if float(candidate_values.mean()) < inside_median + max(8.0, inside_std * 0.20):
                continue
            center = (x + cx + cw / 2.0, y + cy + ch / 2.0)
            if cv2.pointPolygonTest(outer, center, False) <= 0:
                continue
            if cv2.pointPolygonTest(outer, (x + cx, y + cy), True) < 2.0:
                continue
            if cv2.pointPolygonTest(outer, (x + cx + cw, y + cy + ch), True) < 2.0:
                continue
            full = contour + np.array([[[x, y]]])
            candidates.append(full)

    return _merge_cutout_contours(candidates)


def _merge_cutout_contours(contours: list[np.ndarray]) -> list[np.ndarray]:
    merged: list[np.ndarray] = []
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        x, y, w, h = cv2.boundingRect(contour)
        cx, cy = x + w / 2.0, y + h / 2.0
        center_pt = (float(cx), float(cy))
        duplicate = False
        for existing in merged:
            # Reject if the smaller contour's center is inside a larger hole contour
            if cv2.pointPolygonTest(existing, center_pt, False) >= 0:
                duplicate = True
                break
                
            ex, ey, ew, eh = cv2.boundingRect(existing)
            existing_center = np.array([ex + ew / 2.0, ey + eh / 2.0], dtype=np.float64)
            distance = float(np.linalg.norm(np.array([cx, cy]) - existing_center))
            if distance < max(6.0, min(w, h, ew, eh) * 0.45):
                duplicate = True
                break
        if not duplicate:
            merged.append(contour)
    return merged[:24]


def _measure_cutouts(contours: list[np.ndarray], mm_per_px: float) -> list[dict[str, float]]:
    measurements: list[dict[str, float]] = []
    for contour in contours:
        area = cv2.contourArea(contour)
        perimeter = cv2.arcLength(contour, True)
        if area <= 0.0 or perimeter <= 0.0:
            continue
        circularity = 4.0 * math.pi * area / (perimeter * perimeter)
        
        radius_px = math.sqrt(area / math.pi)
        
        # Calculate geometric center using moments for maximum sub-pixel stability
        M = cv2.moments(contour)
        if M["m00"] > 0:
            cx = M["m10"] / M["m00"]
            cy = M["m01"] / M["m00"]
        else:
            (cx, cy), _ = cv2.minEnclosingCircle(contour)
            
        (_, _), (w_px, h_px), _ = cv2.minAreaRect(contour)
        measurements.append(
            {
                "cx": float(cx),
                "cy": float(cy),
                "radius_px": float(radius_px),
                "radius_mm": float(radius_px * mm_per_px),
                "diameter_mm": float(radius_px * 2.0 * mm_per_px),
                "width_mm": float(max(w_px, h_px) * mm_per_px),
                "height_mm": float(min(w_px, h_px) * mm_per_px),
                "area_mm2": float(area * mm_per_px * mm_per_px),
                "circularity": float(circularity),
                "contour": contour,
            }
        )
    return sorted(measurements, key=lambda item: item["area_mm2"], reverse=True)


def _measure_outer_radial_features(contour: np.ndarray, mm_per_px: float) -> list[dict[str, float]]:
    if contour is None or len(contour) < 12:
        return []

    points = contour.reshape(-1, 2).astype(np.float64)
    moments = cv2.moments(contour)
    if abs(moments["m00"]) > 1e-6:
        center = np.array([moments["m10"] / moments["m00"], moments["m01"] / moments["m00"]], dtype=np.float64)
    else:
        center = points.mean(axis=0)

    vectors = points - center
    angles = np.arctan2(vectors[:, 1], vectors[:, 0])
    radii = np.linalg.norm(vectors, axis=1)
    if radii.size < 12:
        return []

    order = np.argsort(angles)
    angles = angles[order]
    radii = radii[order]
    points = points[order]

    bin_count = min(180, max(36, int(len(points) / 2)))
    bins = np.linspace(-math.pi, math.pi, bin_count + 1)
    radial_points: list[tuple[float, float, np.ndarray]] = []
    for idx in range(bin_count):
        mask = (angles >= bins[idx]) & (angles < bins[idx + 1])
        if not np.any(mask):
            continue
        local_indices = np.where(mask)[0]
        farthest_local = local_indices[int(np.argmax(radii[local_indices]))]
        radial_points.append(
            (
                float((bins[idx] + bins[idx + 1]) / 2.0),
                float(radii[farthest_local]),
                points[farthest_local],
            )
        )

    if len(radial_points) < 8:
        return []

    radial_radii = np.array([item[1] for item in radial_points], dtype=np.float64)
    smooth = np.convolve(np.r_[radial_radii[-2:], radial_radii, radial_radii[:2]], np.ones(5) / 5.0, mode="valid")
    features: list[dict[str, float]] = []
    median_radius = float(np.median(smooth))
    prominence = max(3.0, median_radius * 0.035)

    for idx in range(len(radial_points)):
        prev_r = smooth[idx - 1]
        curr_r = smooth[idx]
        next_r = smooth[(idx + 1) % len(radial_points)]
        if curr_r >= prev_r and curr_r >= next_r and curr_r >= median_radius + prominence:
            kind = "tip"
        elif curr_r <= prev_r and curr_r <= next_r and curr_r <= median_radius - prominence:
            kind = "root"
        else:
            continue
        _, radius_px, point = radial_points[idx]
        if features:
            last = features[-1]
            if math.hypot(float(point[0]) - last["x"], float(point[1]) - last["y"]) < max(5.0, median_radius * 0.06):
                if kind == last["kind"] and radius_px <= last["radius_px"]:
                    continue
                features[-1] = {
                    "kind": kind,
                    "x": float(point[0]),
                    "y": float(point[1]),
                    "center_x": float(center[0]),
                    "center_y": float(center[1]),
                    "radius_px": float(radius_px),
                    "radius_mm": float(radius_px * mm_per_px),
                    "angle_deg": float(math.degrees(math.atan2(float(point[1]) - float(center[1]), float(point[0]) - float(center[0])))),
                }
                continue
        features.append(
            {
                "kind": kind,
                "x": float(point[0]),
                "y": float(point[1]),
                "center_x": float(center[0]),
                "center_y": float(center[1]),
                "radius_px": float(radius_px),
                "radius_mm": float(radius_px * mm_per_px),
                "angle_deg": float(math.degrees(math.atan2(float(point[1]) - float(center[1]), float(point[0]) - float(center[0])))),
            }
        )

    return features[:48]


def _check_outer_radial_features(
    profile: CadProfile2D,
    observed_features: list[dict[str, float]],
    tolerance_mm: float,
) -> list[FeatureResult]:
    expected = _cad_outer_radial_specs(profile)
    if not expected:
        return []

    observed_tips = [feature for feature in observed_features if feature["kind"] == "tip"]
    observed_roots = [feature for feature in observed_features if feature["kind"] == "root"]
    results: list[FeatureResult] = []

    expected_tip_count = expected["tip_count"]
    if expected_tip_count >= 4:
        count_diff = abs(len(observed_tips) - int(expected_tip_count))
        results.append(
            FeatureResult(
                "outer_spike_tip_count",
                count_diff <= 2,
                float(len(observed_tips)),
                float(expected_tip_count),
                2.0,
                "Detected outer tooth/spike tips from the live contour. Count allowed ±2 deviation for camera shake.",
            )
        )

    expected_features = _cad_outer_radial_feature_specs(profile)
    results.extend(_compare_radial_feature_radii("tip", expected_features, observed_tips, tolerance_mm))
    results.extend(_compare_radial_feature_radii("root", expected_features, observed_roots, tolerance_mm))

    return results


def _compare_radial_feature_radii(
    kind: str,
    expected_features: list[dict[str, Union[float, str]]],
    observed_features: list[dict[str, float]],
    tolerance_mm: float,
) -> list[FeatureResult]:
    expected_radii = sorted(float(feature["radius_mm"]) for feature in expected_features if feature["kind"] == kind)
    observed_radii = sorted(float(feature["radius_mm"]) for feature in observed_features)
    if not expected_radii:
        return []

    count_diff = abs(len(observed_radii) - len(expected_radii))
    results: list[FeatureResult] = [
        FeatureResult(
            f"outer_spike_{kind}_radius_count",
            count_diff <= 2,
            float(len(observed_radii)),
            float(len(expected_radii)),
            2.0,
            f"Live {kind} radii count matches CAD count within ±2 tolerance.",
        )
    ]

    for idx, expected_radius in enumerate(expected_radii):
        measured_radius = observed_radii[idx] if idx < len(observed_radii) else None
        effective_tolerance = max(tolerance_mm, expected_radius * 0.05)
        passed = measured_radius is not None and abs(measured_radius - expected_radius) <= effective_tolerance
        results.append(
            FeatureResult(
                f"outer_spike_{kind}_{idx + 1}_radius",
                passed,
                measured_radius,
                expected_radius,
                effective_tolerance,
                f"Per-feature CAD outer {kind} radius comparison.",
            )
        )
    return results


def _cad_outer_radial_specs(profile: CadProfile2D) -> Optional[dict[str, float]]:
    features = _cad_outer_radial_feature_specs(profile)
    if not features:
        return None
    tip_values = np.asarray([float(feature["radius_mm"]) for feature in features if feature["kind"] == "tip"], dtype=np.float64)
    root_values = np.asarray([float(feature["radius_mm"]) for feature in features if feature["kind"] == "root"], dtype=np.float64)
    if tip_values.size < 2 and root_values.size < 2:
        return None
    return {
        "tip_count": float(tip_values.size),
        "tip_radius_mm": float(np.median(tip_values)) if tip_values.size else 0.0,
        "root_radius_mm": float(np.median(root_values)) if root_values.size else 0.0,
    }


def _cad_outer_radial_feature_specs(profile: CadProfile2D) -> list[dict[str, Union[float, str]]]:
    polylines = [np.asarray(polyline, dtype=np.float64).reshape(-1, 2) for polyline in profile.polylines if len(polyline) >= 8]
    if not polylines:
        return []
    outer = max(polylines, key=lambda polyline: abs(cv2.contourArea(polyline.astype(np.float32).reshape(-1, 1, 2))))
    if len(outer) < 8:
        return []
    center = np.array([(profile.min_x + profile.max_x) / 2.0, (profile.min_y + profile.max_y) / 2.0], dtype=np.float64)
    contour = outer.astype(np.float32).reshape(-1, 1, 2)
    features = _measure_outer_radial_features(contour, 1.0)
    compact: list[dict[str, Union[float, str]]] = []
    for feature in features:
        compact.append(
            {
                "kind": str(feature["kind"]),
                "radius_mm": float(feature["radius_mm"]),
                "angle_deg": float(feature.get("angle_deg", 0.0)),
            }
        )
    return compact


def _count_radial_peaks(points: np.ndarray, center: np.ndarray, threshold: float) -> int:
    vectors = points - center
    angles = np.arctan2(vectors[:, 1], vectors[:, 0])
    radii = np.linalg.norm(vectors, axis=1)
    order = np.argsort(angles)
    radii = radii[order]
    above = radii >= threshold
    if not np.any(above):
        return 0
    count = 0
    previous = bool(above[-1])
    for value in above:
        current = bool(value)
        if current and not previous:
            count += 1
        previous = current
    return count or 1


def _hole_thresholds(values: np.ndarray) -> list[dict[str, Union[float, str]]]:
    thresholds: list[dict[str, Union[float, str]]] = []
    for percentile in (60, 65, 70, 75, 80):
        thresholds.append({"mode": "bright", "value": float(np.percentile(values, percentile))})
    for percentile in (15, 20, 25):
        thresholds.append({"mode": "dark", "value": float(np.percentile(values, percentile))})
    return thresholds


def _merge_hole_candidates(candidates: list[dict[str, float]]) -> list[dict[str, float]]:
    merged: list[dict[str, float]] = []
    for candidate in sorted(candidates, key=lambda item: item["score"], reverse=True):
        duplicate = False
        for existing in merged:
            distance = math.hypot(candidate["cx"] - existing["cx"], candidate["cy"] - existing["cy"])
            if distance < max(6.0, min(candidate["radius_px"], existing["radius_px"]) * 0.8):
                duplicate = True
                break
        if not duplicate:
            merged.append(candidate)

    filtered: list[dict[str, float]] = []
    for candidate in sorted(merged, key=lambda item: item["radius_px"], reverse=True):
        inside_larger = False
        for existing in filtered:
            distance = math.hypot(candidate["cx"] - existing["cx"], candidate["cy"] - existing["cy"])
            if distance < existing["radius_px"] * 0.85:
                inside_larger = True
                break
        if not inside_larger:
            filtered.append(candidate)

    return sorted(filtered, key=lambda item: item["radius_px"])


def _check_registered_contour_features(
    profile: CadProfile2D,
    frame: np.ndarray,
    outer: np.ndarray,
    tolerance_mm: float,
) -> list[FeatureResult]:
    polylines = [np.asarray(polyline, dtype=np.float64) for polyline in profile.polylines if len(polyline) >= 3]
    if not polylines:
        return []

    x, y, w, h = cv2.boundingRect(outer)
    if w <= 0 or h <= 0:
        return []

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if len(frame.shape) == 3 else frame
    roi_gray = gray[y : y + h, x : x + w]
    if roi_gray.size == 0:
        return []

    edges = cv2.Canny(cv2.GaussianBlur(roi_gray, (3, 3), 0), 35, 140)
    outer_roi = outer - np.array([[[x, y]]])
    cv2.drawContours(edges, [outer_roi], -1, 255, 1)
    distance = cv2.distanceTransform(cv2.bitwise_not(edges), cv2.DIST_L2, 5)

    cad_width = max(profile.width_mm, 1.0)
    cad_height = max(profile.height_mm, 1.0)
    px_per_mm = ((w / cad_width) + (h / cad_height)) / 2.0
    tolerance_px = max(2.0, tolerance_mm * px_per_mm)

    sampled = [_resample_polyline(polyline, max_points=220) for polyline in polylines]
    angle = _best_contour_feature_rotation(profile, sampled, distance, (w, h))

    features: list[FeatureResult] = []
    contour_areas = [abs(cv2.contourArea(polyline.astype(np.float32).reshape(-1, 1, 2))) for polyline in polylines]
    largest_idx = int(np.argmax(contour_areas)) if contour_areas else 0

    for idx, points_mm in enumerate(sampled):
        points_px = _project_points_to_bbox(points_mm, profile, (0, 0, w, h), angle)
        valid_distances = []
        for px, py in points_px:
            ix, iy = int(round(px)), int(round(py))
            if 0 <= ix < distance.shape[1] and 0 <= iy < distance.shape[0]:
                valid_distances.append(float(distance[iy, ix]))

        if not valid_distances:
            features.append(
                FeatureResult(
                    f"cad_contour_{idx + 1}",
                    False,
                    None,
                    0.0,
                    tolerance_mm,
                    "CAD contour projected outside the detected camera object.",
                )
            )
            continue

        distances = np.asarray(valid_distances, dtype=np.float64)
        mean_error_mm = float(np.mean(distances) / max(px_per_mm, 1e-6))
        p90_error_mm = float(np.percentile(distances, 90) / max(px_per_mm, 1e-6))
        feature_kind = "outer_profile" if idx == largest_idx else "internal_cutout_or_curve"
        if feature_kind == "outer_profile":
            max_allowed_mean = max(tolerance_mm * 3.0, tolerance_mm + 2.0)
            max_allowed_p90 = max(tolerance_mm * 5.0, tolerance_mm + 3.5)
        else:
            max_allowed_mean = max(tolerance_mm * 4.0, tolerance_mm + 3.0)
            max_allowed_p90 = max(tolerance_mm * 6.0, tolerance_mm + 5.0)
        passed = mean_error_mm <= max_allowed_mean and p90_error_mm <= max_allowed_p90
        features.append(
            FeatureResult(
                f"cad_contour_{idx + 1}_{feature_kind}",
                passed,
                mean_error_mm,
                0.0,
                max_allowed_mean,
                (
                    f"CAD contour/curve registered with {angle:.1f} deg alignment; "
                    f"mean edge error {mean_error_mm:.3f} mm, p90 {p90_error_mm:.3f} mm."
                ),
            )
        )

    return features


def _best_contour_feature_rotation(
    profile: CadProfile2D,
    sampled_polylines: list[np.ndarray],
    distance: np.ndarray,
    bbox_size: tuple[int, int],
) -> float:
    if not sampled_polylines:
        return 0.0

    w, h = bbox_size
    best_angle = 0.0
    best_score = float("inf")
    for angle in np.linspace(0.0, 355.0, 72):
        scores = []
        for points_mm in sampled_polylines:
            points_px = _project_points_to_bbox(points_mm, profile, (0, 0, w, h), float(angle))
            local = []
            for px, py in points_px[:: max(1, len(points_px) // 80)]:
                ix, iy = int(round(px)), int(round(py))
                if 0 <= ix < distance.shape[1] and 0 <= iy < distance.shape[0]:
                    local.append(min(float(distance[iy, ix]), 25.0))
            if local:
                scores.append(float(np.percentile(local, 70)))
        if not scores:
            continue
        score = float(np.mean(scores))
        if score < best_score:
            best_score = score
            best_angle = float(angle)

    return best_angle


def _project_points_to_bbox(
    points_mm: np.ndarray,
    profile: CadProfile2D,
    bbox: tuple[int, int, int, int],
    angle_deg: float,
) -> np.ndarray:
    x, y, w, h = bbox
    cad_width = max(profile.width_mm, 1.0)
    cad_height = max(profile.height_mm, 1.0)
    pts = np.asarray(points_mm, dtype=np.float64).copy()
    nx = ((pts[:, 0] - profile.min_x) / cad_width) - 0.5
    ny = ((pts[:, 1] - profile.min_y) / cad_height) - 0.5
    theta = math.radians(angle_deg)
    rx = nx * math.cos(theta) - ny * math.sin(theta)
    ry = nx * math.sin(theta) + ny * math.cos(theta)
    return np.column_stack([x + (rx + 0.5) * w, y + (ry + 0.5) * h])


def _resample_polyline(polyline: np.ndarray, max_points: int = 180) -> np.ndarray:
    points = np.asarray(polyline, dtype=np.float64).reshape(-1, 2)
    if len(points) <= max_points:
        return points
    indices = np.linspace(0, len(points) - 1, max_points).astype(np.int32)
    return points[indices]


def _contour_score(profile: CadProfile2D, contour: np.ndarray, image_shape: tuple[int, int]) -> Optional[float]:
    ref = _render_profile_mask(profile, image_shape)
    if ref is None:
        return None
    ref_contours, _ = cv2.findContours(ref, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not ref_contours:
        return None
    ref_contour = max(ref_contours, key=cv2.contourArea)
    try:
        return float(cv2.matchShapes(contour, ref_contour, cv2.CONTOURS_MATCH_I1, 0.0))
    except Exception:
        return None


def _render_profile_mask(profile: CadProfile2D, image_shape: tuple[int, int]) -> Optional[np.ndarray]:
    if not profile.polylines and not profile.circles:
        return None
    h, w = image_shape
    mask = np.zeros((h, w), dtype=np.uint8)
    scale = min(w * 0.55 / max(profile.width_mm, 1.0), h * 0.65 / max(profile.height_mm, 1.0))
    cx, cy = w // 2, h // 2

    def to_px(x_mm: float, y_mm: float) -> tuple[int, int]:
        px = int(cx - profile.width_mm * scale / 2.0 + (x_mm - profile.min_x) * scale)
        py = int(cy - profile.height_mm * scale / 2.0 + (y_mm - profile.min_y) * scale)
        return px, py

    # Draw wireframe
    for polyline in profile.polylines:
        pts = np.array([to_px(float(x), float(y)) for x, y in polyline], dtype=np.int32)
        pts = pts.reshape((-1, 1, 2))
        cv2.fillPoly(mask, [pts], 255)
        
    # Morphological close to bridge small gaps
    kernel_size = max(3, int(scale * 0.05))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    
    # Find outer contour and fill it
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if contours:
        outer_contour = max(contours, key=cv2.contourArea)
        solid_mask = np.zeros_like(mask)
        cv2.fillPoly(solid_mask, [outer_contour], 255)
        
        # Now subtract the circles (holes)
        for circle in profile.circles:
            cv2.circle(solid_mask, to_px(circle.cx, circle.cy), max(1, int(circle.radius * scale)), 0, -1)
            
        return solid_mask
        
    return mask
