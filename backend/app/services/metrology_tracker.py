"""Temporal smoothing for live CAD metrology (fixed station and moving conveyor)."""

from __future__ import annotations

import copy
import math
from typing import Optional

import cv2
import numpy as np

from app.services.cad_metrology import MetrologyResult


class MetrologyStabilizer:
    """
    Reduces flicker and false geometry on moving belts by:
    - Holding the last stable measurement during high motion / blur
    - EMA-smoothing hole centers and radii when the part is steady
    """

    def __init__(self, position_alpha: float = 0.35, radius_alpha: float = 0.28) -> None:
        self.position_alpha = position_alpha
        self.radius_alpha = radius_alpha
        self._last_good: Optional[MetrologyResult] = None
        self._hold_motion_frames = 0
        self._stable_frames = 0

    @staticmethod
    def motion_level(frame: np.ndarray, fg_mask: Optional[np.ndarray]) -> float:
        if fg_mask is None or frame is None or frame.size == 0:
            return 0.0
        mask = fg_mask
        if mask.shape[:2] != frame.shape[:2]:
            mask = cv2.resize(mask, (frame.shape[1], frame.shape[0]), interpolation=cv2.INTER_NEAREST)
        motion_pixels = float(np.count_nonzero(mask > 0))
        frame_area = float(frame.shape[0] * frame.shape[1])
        return motion_pixels / max(frame_area, 1.0)

    def apply(
        self,
        metrology: Optional[MetrologyResult],
        motion_level: float,
        *,
        motion_hold_threshold: float = 0.018,
        min_stable_frames: int = 2,
    ) -> Optional[MetrologyResult]:
        if metrology is None:
            return None

        if not metrology.object_present:
            self._stable_frames = 0
            self._hold_motion_frames = 0
            return metrology

        # Wrong object: return raw measurements without smoothing.
        # Do NOT update _last_good so the correct object's cache is preserved.
        if metrology.wrong_object:
            self._stable_frames = 0
            self._hold_motion_frames = 0
            return metrology

        high_motion = motion_level >= motion_hold_threshold
        if high_motion:
            self._hold_motion_frames += 1
            self._stable_frames = 0
            if self._last_good is not None and self._hold_motion_frames <= 12:
                return self._blend_with_last(metrology, self._last_good, hold_weight=0.82)
            return metrology

        self._hold_motion_frames = 0
        self._stable_frames += 1

        if self._last_good is None or self._stable_frames < min_stable_frames:
            self._last_good = copy.deepcopy(metrology)
            return metrology

        smoothed = self._blend_with_last(metrology, self._last_good, hold_weight=0.0)
        self._last_good = copy.deepcopy(smoothed)
        return smoothed

    def _blend_with_last(
        self,
        current: MetrologyResult,
        previous: MetrologyResult,
        *,
        hold_weight: float,
    ) -> MetrologyResult:
        if hold_weight >= 0.75:
            held = copy.deepcopy(previous)
            held.status = current.status
            held.passed = current.passed
            held.dimension_passed = current.dimension_passed
            held.feature_passed = current.feature_passed
            held.contour_passed = current.contour_passed
            held.issues = list(current.issues)
            held.features = list(current.features)
            return held

        out = copy.deepcopy(current)
        pa = self.position_alpha
        ra = self.radius_alpha

        if out.contour is not None and previous.contour is not None and len(out.contour) == len(previous.contour):
            blended = out.contour.astype(np.float64) * (1.0 - pa) + previous.contour.astype(np.float64) * pa
            out.contour = blended.astype(np.int32)

        merged_holes = []
        for hole in out.detected_holes:
            prev = None
            best_dist = 1e9
            for ph in previous.detected_holes:
                dist = math.hypot(hole["cx"] - ph["cx"], hole["cy"] - ph["cy"])
                radius_gate = max(12.0, hole.get("radius_px", 8.0) * 0.95)
                if dist > radius_gate:
                    continue
                expected_delta = abs(
                    float(hole.get("expected_radius_mm", 0.0))
                    - float(ph.get("expected_radius_mm", 0.0))
                )
                if expected_delta > 1.5:
                    continue
                if dist < best_dist:
                    best_dist = dist
                    prev = ph
            if prev is None:
                merged_holes.append(hole)
                continue
            merged = dict(hole)
            merged["cx"] = hole["cx"] * (1.0 - pa) + prev["cx"] * pa
            merged["cy"] = hole["cy"] * (1.0 - pa) + prev["cy"] * pa
            merged["radius_px"] = hole["radius_px"] * (1.0 - ra) + prev["radius_px"] * ra
            if "radius_mm" in hole and "radius_mm" in prev:
                merged["radius_mm"] = hole["radius_mm"] * (1.0 - ra) + prev["radius_mm"] * ra
                merged["diameter_mm"] = merged["radius_mm"] * 2.0
            merged_holes.append(merged)
        out.detected_holes = merged_holes

        out.measured_width_mm = current.measured_width_mm * (1.0 - pa) + previous.measured_width_mm * pa
        out.measured_height_mm = current.measured_height_mm * (1.0 - pa) + previous.measured_height_mm * pa
        return out
