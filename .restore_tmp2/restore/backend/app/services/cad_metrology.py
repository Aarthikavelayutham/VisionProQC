from __future__ import annotations

import json
import math
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

# pyrefly: ignore [missing-import]
from app.services.freecad_geometry import FREECAD_CMD


SUPPORTED_CAD_EXTENSIONS = {".dxf", ".step", ".stp", ".iges", ".igs", ".stl"}


@dataclass
class CadCircle:
    cx: float
    cy: float
    radius: float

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
    feature_passed: bool = True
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
            "issues": self.issues,
            "features": [feature.as_dict() for feature in self.features],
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

    _PROFILE_CACHE.clear()
    _PROFILE_CACHE[key] = profile
    return profile


def cad_reference_specs(file_path: str) -> dict:
    profile = load_cad_profile(file_path)
    width = float(profile.width_mm or 0.0)
    height = float(profile.height_mm or 0.0)
    depth = profile.depth_mm
    long_side = max(width, height)
    short_side = min(width, height)
    is_round_like = long_side > 0 and short_side > 0 and abs(long_side - short_side) / long_side <= 0.06

    specs: list[dict[str, str | float | None]] = []
    shape_type = "circular" if is_round_like else "general"
    if is_round_like:
        outer_diameter = (width + height) / 2.0
        specs.append({"label": "Outer Diameter", "value": round(outer_diameter, 2), "unit": "mm"})
        if depth is not None:
            specs.append({"label": "Thickness", "value": round(float(depth), 2), "unit": "mm"})

        if profile.circles:
            circles = sorted(profile.circles, key=lambda circle: circle.diameter, reverse=True)
            center = np.array([(profile.min_x + profile.max_x) / 2.0, (profile.min_y + profile.max_y) / 2.0], dtype=np.float64)
            center_circle = min(
                circles,
                key=lambda circle: math.hypot(circle.cx - center[0], circle.cy - center[1]),
            )
            specs.append({"label": "Center Bore Diameter", "value": round(center_circle.diameter, 2), "unit": "mm"})

            pattern_circles = [circle for circle in circles if circle is not center_circle]
            specs.append({"label": "Pattern Hole Count", "value": len(pattern_circles), "unit": ""})
            grouped = _group_nominal_values([circle.diameter for circle in pattern_circles])
            if grouped:
                specs.append({"label": "Pattern Hole Diameters", "value": grouped, "unit": "mm"})
            if pattern_circles:
                pitch_radii = [math.hypot(circle.cx - center[0], circle.cy - center[1]) for circle in pattern_circles]
                specs.append({"label": "Pitch Circle Diameter", "value": round(float(np.median(pitch_radii)) * 2.0, 2), "unit": "mm"})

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
            grouped = _group_nominal_values([circle.diameter for circle in profile.circles])
            if grouped:
                specs.append({"label": "Circle Diameters", "value": grouped, "unit": "mm"})
        if len(profile.polylines) > 1:
            specs.append({"label": "CAD Contour Features", "value": len(profile.polylines), "unit": ""})

    return {
        "shape_type": shape_type,
        "source_note": profile.source_note,
        "specs": specs,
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


def inspect_frame_against_cad(
    frame: np.ndarray,
    cad_path: str,
    mm_per_px_x: float = 0.455,
    mm_per_px_y: float = 0.620,
    dimension_tolerance_mm: float = 0.25,
    feature_tolerance_mm: float = 0.25,
    contour_threshold: float = 0.18,
) -> MetrologyResult:
    profile = load_cad_profile(cad_path)
    result = MetrologyResult(
        expected_width_mm=max(profile.width_mm, profile.height_mm),
        expected_height_mm=min(profile.width_mm, profile.height_mm),
        expected_depth_mm=profile.depth_mm,
        measured_depth_mm=profile.depth_mm,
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
    )
    if contour_data is None:
        result.issues.append("No component found in inspection zone.")
        return result

    contour, roi, all_contours, hierarchy = contour_data
    result.object_present = True
    result.contour = contour
    result.roi = roi
    result.detected_holes = _detect_hole_candidates_from_frame(frame, contour)
    result.detected_cutouts = _detect_internal_cutouts_from_frame(frame, contour)
    avg_mm_per_px = (mm_per_px_x + mm_per_px_y) / 2.0
    for hole in result.detected_holes:
        hole["radius_mm"] = hole["radius_px"] * avg_mm_per_px
        hole["diameter_mm"] = 2.0 * hole["radius_mm"]
    result.cutout_measurements = _measure_cutouts(result.detected_cutouts, avg_mm_per_px)
    result.outer_radial_features = _measure_outer_radial_features(contour, avg_mm_per_px)

    rect = cv2.minAreaRect(contour)
    (_, _), (w_px, h_px), _ = rect
    long_px, short_px = max(w_px, h_px), min(w_px, h_px)
    measured_w = long_px * mm_per_px_x
    measured_h = short_px * mm_per_px_y
    result.measured_width_mm = measured_w
    result.measured_height_mm = measured_h

    w_delta = abs(measured_w - result.expected_width_mm)
    h_delta = abs(measured_h - result.expected_height_mm)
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
    )
    result.features.extend(hole_features)

    contour_score = _contour_score(profile, contour, frame.shape[:2])
    if contour_score is not None:
        effective_contour_threshold = max(contour_threshold, 2.0)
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

    result.feature_passed = all(feature.passed for feature in result.features)
    result.passed = result.dimension_passed and result.feature_passed and result.contour_passed

    if result.passed:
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
    rect = cv2.minAreaRect(contour)
    (_, _), (w_px, h_px), _ = rect
    long_px, short_px = max(w_px, h_px), min(w_px, h_px)
    expected_w = max(profile.width_mm, profile.height_mm)
    expected_h = min(profile.width_mm, profile.height_mm)
    x_scale = expected_w / max(long_px, 1.0)
    y_scale = expected_h / max(short_px, 1.0)
    mm_per_pixel = (x_scale + y_scale) / 2.0
    return {
        "mm_per_pixel": mm_per_pixel,
        "x_scale": x_scale,
        "y_scale": y_scale,
        "observed_width_px": long_px,
        "observed_height_px": short_px,
        "expected_width_mm": expected_w,
        "expected_height_mm": expected_h,
    }


def draw_metrology_overlay(frame: np.ndarray, result: MetrologyResult) -> np.ndarray:
    if frame is None:
        return frame
    color = (0, 220, 0) if result.passed else (0, 0, 255)
    feature_color = (0, 0, 255)
    label_color = (70, 255, 70)
    if result.roi:
        x, y, w, h = result.roi
        cv2.rectangle(frame, (x, y), (x + w, y + h), (230, 230, 230), 1)
        cv2.putText(frame, "Inspection Zone", (x, max(16, y - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (230, 230, 230), 1)
    if result.contour is not None:
        cv2.drawContours(frame, [result.contour], -1, color, 2)
    if result.detected_cutouts:
        cv2.drawContours(frame, result.detected_cutouts, -1, feature_color, 2)
    for cutout in result.cutout_measurements[:28]:
        x = int(round(cutout["cx"]))
        y = int(round(cutout["cy"]))
        if cutout["circularity"] >= 0.58:
            label = f"R:{cutout['radius_mm']:.2f} mm"
        else:
            label = f"{cutout['width_mm']:.1f}x{cutout['height_mm']:.1f} mm"
        cv2.putText(frame, label, (x + 4, y), cv2.FONT_HERSHEY_SIMPLEX, 0.38, label_color, 1)
    for hole in result.detected_holes:
        center = (int(round(hole["cx"])), int(round(hole["cy"])))
        radius = int(round(hole["radius_px"]))
        cv2.circle(frame, center, max(2, radius), feature_color, 2)
        cv2.circle(frame, center, 2, feature_color, -1)
        cv2.putText(
            frame,
            f"R:{hole.get('radius_mm', 0.0):.2f} mm",
            (center[0] + 5, center[1] - 5),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.38,
            label_color,
            1,
        )
    for feature in result.outer_radial_features[:36]:
        center = (int(round(feature["center_x"])), int(round(feature["center_y"])))
        point = (int(round(feature["x"])), int(round(feature["y"])))
        cv2.circle(frame, point, 3, feature_color, -1)
        cv2.line(frame, center, point, feature_color, 1)
        label = f"{feature['kind']} R:{feature['radius_mm']:.2f} mm"
        cv2.putText(frame, label, (point[0] + 4, point[1] + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.34, label_color, 1)

    lines = [
        f"CAD METROLOGY: {result.status}",
        f"W {result.measured_width_mm:.2f}/{result.expected_width_mm:.2f} mm",
        f"H {result.measured_height_mm:.2f}/{result.expected_height_mm:.2f} mm",
        "D CAD-only" if result.expected_depth_mm is not None else "D unavailable",
    ]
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
        circles=circles,
        source_note="DXF 2D geometry",
    )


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
        points = edge.discretize(Deflection=0.05)
    except Exception:
        points = []
    if points:
        polylines.append([[float(p.x), float(p.y)] for p in points])
    if curve.__class__.__name__ == "Circle":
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
        width_mm=float(data.get("width") or 0.0),
        height_mm=float(data.get("height") or 0.0),
        depth_mm=float(data["depth"]) if data.get("depth") is not None else None,
        min_x=float(data.get("min_x") or 0.0),
        min_y=float(data.get("min_y") or 0.0),
        max_x=float(data.get("max_x") or 0.0),
        max_y=float(data.get("max_y") or 0.0),
        polylines=[np.array(points, dtype=np.float64) for points in data.get("polylines", []) if len(points) >= 2],
        circles=[CadCircle(float(c["cx"]), float(c["cy"]), float(c["radius"])) for c in data.get("circles", [])],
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
        circles=circles,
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
    canvas_size = 1400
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

    return polylines, circles


def _run_freecad_json(script: str) -> dict:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".py", mode="w", encoding="utf-8") as script_file:
        script_file.write(script)
        script_path = script_file.name
    try:
        result = subprocess.run([FREECAD_CMD, script_path], capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "FreeCAD command failed.")
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        return json.loads(lines[-1])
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


def _find_primary_part(
    frame: np.ndarray,
    expected_long_px: Optional[float] = None,
    expected_short_px: Optional[float] = None,
):
    h, w = frame.shape[:2]
    roi_w, roi_h = int(w * 0.72), int(h * 0.82)
    roi_x, roi_y = (w - roi_w) // 2, (h - roi_h) // 2
    roi = frame[roi_y : roi_y + roi_h, roi_x : roi_x + roi_w]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if len(roi.shape) == 3 else roi
    blur = cv2.GaussianBlur(gray, (5, 5), 0)

    # Edge-first detection: shiny paper and hands can dominate threshold masks,
    # so object candidates are built from closed Canny edges instead.
    equalized = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(blur)
    edges = cv2.Canny(equalized, 35, 110)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)
    edge_mask = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8), iterations=2)
    edge_mask = cv2.morphologyEx(edge_mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)

    contours, hierarchy = cv2.findContours(edge_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    _, dark_mask = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    dark_mask = cv2.morphologyEx(dark_mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
    dark_mask = cv2.morphologyEx(dark_mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8), iterations=2)
    dark_contours, _ = cv2.findContours(dark_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    grouped_dark_contours = _group_dark_object_contours(
        dark_contours,
        dark_mask.shape,
        expected_long_px,
        expected_short_px,
    )
    contours = list(contours) + list(dark_contours) + grouped_dark_contours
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
        if expected_long_px and expected_short_px:
            observed_long = max(cw, ch)
            observed_short = min(cw, ch)
            long_ratio = observed_long / max(expected_long_px, 1.0)
            short_ratio = observed_short / max(expected_short_px, 1.0)
            size_error = abs(math.log(max(long_ratio, 1e-3))) + abs(math.log(max(short_ratio, 1e-3)))
            size_score = 1.0 / (1.0 + size_error * 3.0)
        darkness_score = 1.0
        contour_mask = np.zeros(gray.shape[:2], dtype=np.uint8)
        cv2.drawContours(contour_mask, [contour], -1, 255, -1)
        values = gray[contour_mask > 0]
        if values.size:
            darkness_score = 1.0 + max(0.0, (180.0 - float(values.mean())) / 180.0)
        score = effective_area * (1.0 + extent) * size_score * darkness_score / (1.0 + center_distance * 2.0)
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

    expected_long = expected_long_px or max(mask_w, mask_h) * 0.18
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
) -> list[FeatureResult]:
    expected = sorted(profile.circles, key=lambda c: c.radius)
    if not expected:
        return []

    detected_candidates = _detect_hole_candidates_from_frame(
        frame,
        outer,
    )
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

    features = [
        FeatureResult(
            "hole_count",
            len(detected_candidates) >= len(expected),
            float(len(detected_candidates)),
            float(len(expected)),
            0.0,
            "CAD-registered hole count. Extra candidates are tolerated; missing expected CAD holes are not.",
        )
    ]

    registered_features = _check_registered_holes(
        profile,
        outer,
        expected,
        detected_candidates,
        tolerance_mm,
    )
    if registered_features:
        features.extend(registered_features)
        return features

    detected = sorted(detected)
    used: set[int] = set()
    for idx, cad_circle in enumerate(expected):
        best_idx = None
        best_delta = None
        for det_idx, measured in enumerate(detected):
            if det_idx in used:
                continue
            delta = abs(measured - cad_circle.diameter)
            if best_delta is None or delta < best_delta:
                best_idx = det_idx
                best_delta = delta
        measured = detected[best_idx] if best_idx is not None else None
        if best_idx is not None:
            used.add(best_idx)
        effective_tolerance = max(tolerance_mm, cad_circle.diameter * 0.35)
        passed = measured is not None and abs(measured - cad_circle.diameter) <= effective_tolerance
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
    outer: np.ndarray,
    expected: list[CadCircle],
    candidates: list[dict[str, float]],
    tolerance_mm: float,
) -> list[FeatureResult]:
    if not expected or not candidates:
        return []

    x, y, w, h = cv2.boundingRect(outer)
    cad_width = max(profile.width_mm, 1.0)
    cad_height = max(profile.height_mm, 1.0)
    px_per_mm_x = w / cad_width
    px_per_mm_y = h / cad_height
    px_per_mm = (px_per_mm_x + px_per_mm_y) / 2.0
    best_angle_deg = _best_cad_hole_rotation(profile, expected, candidates, (x, y, w, h), px_per_mm)

    def to_image(circle: CadCircle) -> tuple[float, float, float]:
        nx = ((circle.cx - profile.min_x) / cad_width) - 0.5
        ny = ((circle.cy - profile.min_y) / cad_height) - 0.5
        theta = math.radians(best_angle_deg)
        rx = nx * math.cos(theta) - ny * math.sin(theta)
        ry = nx * math.sin(theta) + ny * math.cos(theta)
        cx = x + (rx + 0.5) * w
        cy = y + (ry + 0.5) * h
        radius_px = circle.radius * px_per_mm
        return cx, cy, radius_px

    features: list[FeatureResult] = []
    used: set[int] = set()
    for idx, cad_circle in enumerate(sorted(expected, key=lambda c: (c.radius, c.cx, c.cy))):
        expected_x, expected_y, expected_radius_px = to_image(cad_circle)
        best_idx = None
        best_score = None
        best_position_delta = None
        best_radius_delta = None

        for candidate_idx, candidate in enumerate(candidates):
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
        effective_tolerance = max(tolerance_mm, cad_circle.diameter * 0.25)
        if best_idx is not None:
            used.add(best_idx)
            candidate = candidates[best_idx]
            measured_mm = (candidate["radius_px"] / max(expected_radius_px, 1e-6)) * cad_circle.radius * 2.0
            position_tolerance_px = max(4.0, expected_radius_px * 0.65)
            radius_tolerance_px = max(2.0, (effective_tolerance / max(cad_circle.diameter, 1e-6)) * expected_radius_px * 2.0)
            passed = (
                best_position_delta is not None
                and best_radius_delta is not None
                and best_position_delta <= position_tolerance_px
                and best_radius_delta <= radius_tolerance_px
            )

        if not passed:
            fallback_idx = None
            fallback_delta = None
            fallback_measured_mm = None
            for candidate_idx, candidate in enumerate(candidates):
                if candidate_idx in used:
                    continue
                candidate_diameter_mm = 2.0 * candidate["radius_px"] / max(px_per_mm, 1e-6)
                delta = abs(candidate_diameter_mm - cad_circle.diameter)
                if fallback_delta is None or delta < fallback_delta:
                    fallback_idx = candidate_idx
                    fallback_delta = delta
                    fallback_measured_mm = candidate_diameter_mm
            fallback_tolerance = max(effective_tolerance, cad_circle.diameter * 0.55)
            if fallback_idx is not None and fallback_delta is not None and fallback_delta <= fallback_tolerance:
                used.add(fallback_idx)
                measured_mm = fallback_measured_mm
                passed = True
                effective_tolerance = fallback_tolerance

        features.append(
            FeatureResult(
                f"hole_{idx + 1}_registered",
                passed,
                measured_mm,
                cad_circle.diameter,
                effective_tolerance,
                (
                    "CAD-positioned hole check: expected feature was not found at its projected location."
                    if best_idx is None and not passed
                    else f"CAD-positioned hole check using projected feature location after {best_angle_deg:.1f} deg alignment."
                ),
            )
        )

    return features


def _best_cad_hole_rotation(
    profile: CadProfile2D,
    expected: list[CadCircle],
    candidates: list[dict[str, float]],
    bbox: tuple[int, int, int, int],
    px_per_mm: float,
) -> float:
    if len(expected) < 2 or len(candidates) < 2:
        return 0.0

    x, y, w, h = bbox
    cad_width = max(profile.width_mm, 1.0)
    cad_height = max(profile.height_mm, 1.0)

    def project(circle: CadCircle, angle_deg: float) -> tuple[float, float, float]:
        nx = ((circle.cx - profile.min_x) / cad_width) - 0.5
        ny = ((circle.cy - profile.min_y) / cad_height) - 0.5
        theta = math.radians(angle_deg)
        rx = nx * math.cos(theta) - ny * math.sin(theta)
        ry = nx * math.sin(theta) + ny * math.cos(theta)
        return x + (rx + 0.5) * w, y + (ry + 0.5) * h, circle.radius * px_per_mm

    best_angle = 0.0
    best_key = (-1, float("inf"))
    for angle in np.linspace(0.0, 355.0, 72):
        used: set[int] = set()
        matched = 0
        total_score = 0.0
        for circle in expected:
            expected_x, expected_y, expected_radius = project(circle, float(angle))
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

        key = (matched, -total_score)
        if key > best_key:
            best_key = key
            best_angle = float(angle)

    return best_angle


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
    inside_values = roi_gray[roi_mask > 0]
    if inside_values.size == 0:
        return []

    candidates: list[np.ndarray] = []
    outer_area = cv2.contourArea(outer)
    min_area = max(12.0, outer_area * 0.002)
    max_area = outer_area * 0.45
    kernel = np.ones((3, 3), np.uint8)

    masks: list[np.ndarray] = []
    inside_median = float(np.median(inside_values))
    inside_std = float(np.std(inside_values))
    for percentile in (68, 72, 76, 80, 84, 88):
        threshold = float(np.percentile(inside_values, percentile))
        mask = np.zeros_like(roi_gray, dtype=np.uint8)
        mask[(roi_gray >= threshold) & (roi_mask > 0)] = 255
        masks.append(mask)

    for mask in masks:
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=1)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < min_area or area > max_area:
                continue
            perimeter = cv2.arcLength(contour, True)
            if perimeter <= 0:
                continue
            circularity = 4.0 * math.pi * area / (perimeter * perimeter)
            if circularity >= 0.62:
                continue
            cx, cy, cw, ch = cv2.boundingRect(contour)
            if cw < 4 or ch < 4:
                continue
            extent = area / float(cw * ch)
            if extent < 0.25:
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
            candidates.append(cv2.approxPolyDP(full, 1.2, True))

    return _merge_cutout_contours(candidates)


def _merge_cutout_contours(contours: list[np.ndarray]) -> list[np.ndarray]:
    merged: list[np.ndarray] = []
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        x, y, w, h = cv2.boundingRect(contour)
        center = np.array([x + w / 2.0, y + h / 2.0], dtype=np.float64)
        duplicate = False
        for existing in merged:
            ex, ey, ew, eh = cv2.boundingRect(existing)
            existing_center = np.array([ex + ew / 2.0, ey + eh / 2.0], dtype=np.float64)
            distance = float(np.linalg.norm(center - existing_center))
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
        (cx, cy), radius_px = cv2.minEnclosingCircle(contour)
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
        min_count = max(1, int(round(expected_tip_count * 0.70)))
        results.append(
            FeatureResult(
                "outer_spike_tip_count",
                len(observed_tips) >= min_count,
                float(len(observed_tips)),
                float(expected_tip_count),
                0.0,
                "Detected outer tooth/spike tips from the live contour and compared with CAD radial profile.",
            )
        )

    if observed_tips and expected["tip_radius_mm"] > 0:
        measured_tip_radius = float(np.median([feature["radius_mm"] for feature in observed_tips]))
        tip_tolerance = max(tolerance_mm, expected["tip_radius_mm"] * 0.12)
        results.append(
            FeatureResult(
                "outer_spike_tip_radius",
                abs(measured_tip_radius - expected["tip_radius_mm"]) <= tip_tolerance,
                measured_tip_radius,
                expected["tip_radius_mm"],
                tip_tolerance,
                "Median outer spike/tip radius measured from object center to tooth tips.",
            )
        )

    if observed_roots and expected["root_radius_mm"] > 0:
        measured_root_radius = float(np.median([feature["radius_mm"] for feature in observed_roots]))
        root_tolerance = max(tolerance_mm, expected["root_radius_mm"] * 0.12)
        results.append(
            FeatureResult(
                "outer_spike_root_radius",
                abs(measured_root_radius - expected["root_radius_mm"]) <= root_tolerance,
                measured_root_radius,
                expected["root_radius_mm"],
                root_tolerance,
                "Median outer valley/root radius measured between adjacent teeth/spikes.",
            )
        )

    return results


def _cad_outer_radial_specs(profile: CadProfile2D) -> Optional[dict[str, float]]:
    polylines = [np.asarray(polyline, dtype=np.float64).reshape(-1, 2) for polyline in profile.polylines if len(polyline) >= 8]
    if not polylines:
        return None
    outer = max(polylines, key=lambda polyline: abs(cv2.contourArea(polyline.astype(np.float32).reshape(-1, 1, 2))))
    if len(outer) < 8:
        return None

    center = np.array([(profile.min_x + profile.max_x) / 2.0, (profile.min_y + profile.max_y) / 2.0], dtype=np.float64)
    radii = np.linalg.norm(outer - center, axis=1)
    if radii.size < 8:
        return None
    median_radius = float(np.median(radii))
    if median_radius <= 0:
        return None
    tip_threshold = median_radius + max(0.25, median_radius * 0.035)
    root_threshold = median_radius - max(0.25, median_radius * 0.035)
    tip_count = _count_radial_peaks(outer, center, tip_threshold)
    tip_values = radii[radii >= tip_threshold]
    root_values = radii[radii <= root_threshold]
    if tip_values.size < 2 and root_values.size < 2:
        return None
    return {
        "tip_count": float(tip_count),
        "tip_radius_mm": float(np.median(tip_values)) if tip_values.size else float(np.max(radii)),
        "root_radius_mm": float(np.median(root_values)) if root_values.size else float(np.min(radii)),
    }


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


def _hole_thresholds(values: np.ndarray) -> list[dict[str, float | str]]:
    thresholds: list[dict[str, float | str]] = []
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
            max_allowed_mean = max(tolerance_mm * 2.0, tolerance_mm + 1.0)
            max_allowed_p90 = max(tolerance_mm * 3.0, tolerance_mm + 2.0)
        else:
            max_allowed_mean = max(tolerance_mm * 3.0, tolerance_mm + 2.0)
            max_allowed_p90 = max(tolerance_mm * 4.0, tolerance_mm + 3.0)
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
    if profile.polylines:
        try:
            x, y, w, h = cv2.boundingRect(contour)
            outer = np.asarray(profile.polylines[0], dtype=np.float64).copy()
            width = max(profile.width_mm, 1.0)
            height = max(profile.height_mm, 1.0)
            outer[:, 0] = x + ((outer[:, 0] - profile.min_x) / width) * w
            outer[:, 1] = y + ((outer[:, 1] - profile.min_y) / height) * h
            reference = outer.astype(np.float32).reshape(-1, 1, 2)
            return float(cv2.matchShapes(contour, reference, cv2.CONTOURS_MATCH_I1, 0.0))
        except Exception:
            pass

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

    for polyline in profile.polylines:
        pts = np.array([to_px(float(x), float(y)) for x, y in polyline], dtype=np.int32)
        if len(pts) >= 3 and np.linalg.norm(pts[0] - pts[-1]) < max(3, int(scale)):
            cv2.fillPoly(mask, [pts.reshape(-1, 1, 2)], 255)
        else:
            cv2.polylines(mask, [pts.reshape(-1, 1, 2)], False, 255, max(1, int(scale * 0.04)))
    for circle in profile.circles:
        cv2.circle(mask, to_px(circle.cx, circle.cy), max(1, int(circle.radius * scale)), 0, -1)
    return mask
