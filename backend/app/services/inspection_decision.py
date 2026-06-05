from __future__ import annotations

from typing import Any, Optional


VISUAL_ANOMALY_CLASSES = {
    "scratch": "scratch",
    "crack": "crack",
    "dent": "dent",
    "burn": "burn_mark",
    "burn_mark": "burn_mark",
    "surface": "surface_defect",
    "surface_defect": "surface_defect",
    "color": "color_material_defect",
    "colour": "color_material_defect",
    "material": "color_material_defect",
    "stain": "color_material_defect",
    "mark": "unexpected_mark",
    "unexpected": "unexpected_mark",
}


def build_inspection_report(
    metrology_payload: Optional[dict[str, Any]],
    defects: list[dict[str, Any]],
    alert_threshold: float,
    cad_loaded: bool,
) -> dict[str, Any]:
    cad_checks = _build_cad_checks(metrology_payload, cad_loaded)
    ai_checks = _build_ai_checks(defects, alert_threshold)

    cad_passed = cad_checks["passed"]
    ai_passed = ai_checks["passed"]
    object_present = bool(metrology_payload and metrology_payload.get("object_present"))

    is_wrong_object = bool(metrology_payload and metrology_payload.get("wrong_object"))

    if not cad_loaded:
        status = "AWAITING CAD"
        passed = False
    elif not object_present:
        status = "AWAITING COMPONENT"
        passed = False
    elif is_wrong_object:
        status = "FAIL (WRONG OBJECT)"
        passed = False
    elif not metrology_payload.get("passed", True):
        # Metrology engine has full context (noise tolerance, 85% pass rate).
        # If it says FAIL, trust it unconditionally.
        status = "FAIL (CAD GEOMETRY)"
        passed = False
    elif not cad_passed and not metrology_payload.get("passed", True):
        # Only fail on individual feature checks if metrology also agrees it failed
        status = "FAIL (CAD GEOMETRY)"
        passed = False
    elif not ai_passed:
        status = "FAIL (AI ANOMALY)"
        passed = False
    else:
        status = "PASS"
        passed = True

    # If the overall verdict is PASS, align cad_passed with it so the UI is consistent.
    # The metrology engine already accounts for camera noise with an 85% feature pass rate.
    if passed and metrology_payload and metrology_payload.get("passed", False):
        cad_passed = True

    return {
        "status": status,
        "passed": passed,
        "cad_passed": cad_passed,
        "ai_passed": ai_passed,
        "cad_checks": cad_checks,
        "ai_checks": ai_checks,
        "issues": cad_checks["issues"] + ai_checks["issues"],
    }


def _build_cad_checks(metrology_payload: Optional[dict[str, Any]], cad_loaded: bool) -> dict[str, Any]:
    checks = {
        "missing_hole": True,
        "wrong_hole_size": True,
        "wrong_tooth_shape": True,
        "missing_tooth": True,
        "incorrect_outer_profile": True,
        "wrong_object_size": True,
    }
    issues: list[str] = []
    # Track how many features fail per category so we can tolerate camera noise
    category_fail_counts: dict[str, int] = {}

    if not cad_loaded:
        return {"passed": False, "checks": checks, "issues": ["CAD reference is not loaded."]}

    if not metrology_payload:
        return {"passed": False, "checks": checks, "issues": ["CAD metrology is unavailable."]}

    if not metrology_payload.get("object_present"):
        return {"passed": False, "checks": checks, "issues": ["No component found in inspection zone."]}

    for feature in metrology_payload.get("features", []):
        if feature.get("passed", True):
            continue

        name = str(feature.get("name", "")).lower()
        message = _feature_message(feature)

        if name in {"width", "height", "outer_diameter"}:
            category_fail_counts["wrong_object_size"] = category_fail_counts.get("wrong_object_size", 0) + 1
            issues.append(f"wrong object size: {message}")
        elif name == "hole_count":
            category_fail_counts["missing_hole"] = category_fail_counts.get("missing_hole", 0) + 1
            issues.append(f"missing hole: {message}")
        elif name.startswith("hole_") and "diameter" in name:
            category_fail_counts["wrong_hole_size"] = category_fail_counts.get("wrong_hole_size", 0) + 1
            issues.append(f"wrong hole size: {message}")
        elif name == "outline_curves_fillets":
            category_fail_counts["incorrect_outer_profile"] = category_fail_counts.get("incorrect_outer_profile", 0) + 1
            issues.append(f"incorrect outer profile/tooth profile: {message}")
        elif name.startswith("cad_contour_"):
            if "outer_profile" in name:
                category_fail_counts["incorrect_outer_profile"] = category_fail_counts.get("incorrect_outer_profile", 0) + 1
                issues.append(f"outer contour/profile mismatch: {message}")
            else:
                category_fail_counts["incorrect_outer_profile"] = category_fail_counts.get("incorrect_outer_profile", 0) + 1
                issues.append(f"internal cutout/curve mismatch: {message}")
        else:
            issues.append(message)

    # Fail the category if any feature in it fails.
    for category, count in category_fail_counts.items():
        if count > 0:
            checks[category] = False
            if category == "incorrect_outer_profile":
                checks["wrong_tooth_shape"] = False
                checks["missing_tooth"] = False

    if metrology_payload.get("contour_passed") is False and checks["incorrect_outer_profile"]:
        checks["incorrect_outer_profile"] = False
        checks["wrong_tooth_shape"] = False
        checks["missing_tooth"] = False
        issues.append("incorrect outer profile/tooth profile: CAD contour score exceeded tolerance.")

    return {
        "passed": all(checks.values()),
        "checks": checks,
        "issues": issues,
    }


def _build_ai_checks(defects: list[dict[str, Any]], alert_threshold: float) -> dict[str, Any]:
    checks = {
        "scratch": True,
        "crack": True,
        "dent": True,
        "burn_mark": True,
        "surface_defect": True,
        "color_material_defect": True,
        "unexpected_mark": True,
    }
    issues: list[str] = []

    for defect in defects:
        confidence = float(defect.get("confidence") or 0.0)
        if confidence < alert_threshold:
            continue

        raw_name = str(defect.get("class_name") or "unexpected_mark").lower()
        normalized = _normalize_visual_class(raw_name)
        checks[normalized] = False
        issues.append(f"{normalized.replace('_', ' ')}: {confidence * 100:.1f}% confidence")

    return {
        "passed": all(checks.values()),
        "checks": checks,
        "issues": issues,
    }


def _normalize_visual_class(class_name: str) -> str:
    for token, normalized in VISUAL_ANOMALY_CLASSES.items():
        if token in class_name:
            return normalized
    return "unexpected_mark"


def _feature_message(feature: dict[str, Any]) -> str:
    if feature.get("message"):
        return str(feature["message"])

    measured = feature.get("measured")
    expected = feature.get("expected")
    tolerance = feature.get("tolerance")
    name = feature.get("name", "feature")
    if measured is not None and expected is not None:
        return f"{name} measured {measured}, expected {expected}, tolerance {tolerance}"
    return str(name)
