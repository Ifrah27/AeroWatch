"""Site zones drawn on a reference frame and carried to other frames of the same flight."""
from __future__ import annotations

import cv2
import numpy as np

ALIGN_WIDTH = 960


def features(image: np.ndarray):
    h, w = image.shape[:2]
    small = cv2.resize(image, (ALIGN_WIDTH, int(h * ALIGN_WIDTH / w)))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    keypoints, desc = cv2.SIFT_create(2500).detectAndCompute(gray, None)
    # Work in normalised coordinates so the homography is resolution independent.
    pts = np.float32([k.pt for k in keypoints]).reshape(-1, 2) / np.float32([small.shape[1], small.shape[0]])
    return pts, desc


def homography(ref, cur, min_inliers: int = 40) -> np.ndarray | None:
    """Homography from reference to current frame, in normalised coordinates."""
    (p1, d1), (p2, d2) = ref, cur
    if d1 is None or d2 is None:
        return None
    pairs = cv2.BFMatcher().knnMatch(d1, d2, k=2)
    good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < 0.75 * n.distance]
    if len(good) < min_inliers:
        return None
    src = np.float32([p1[m.queryIdx] for m in good]) * 1000
    dst = np.float32([p2[m.trainIdx] for m in good]) * 1000
    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 6.0)
    if H is None or int(mask.sum()) < min_inliers:
        return None
    S = np.diag([1000.0, 1000.0, 1.0])
    return np.linalg.inv(S) @ H @ S


def warp(points, H: np.ndarray) -> np.ndarray:
    pts = np.float32(points).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(pts, H).reshape(-1, 2)


def visible_share(polygon: np.ndarray) -> float:
    pts = np.float32(polygon) * 200
    area = cv2.contourArea(pts)
    if area <= 0 or not np.isfinite(pts).all():
        return 0.0
    mask = np.zeros((200, 200), np.uint8)
    cv2.fillPoly(mask, [np.int32(np.clip(pts, -2000, 2000))], 1)
    return min(1.0, float(mask.sum()) / area)


def zone_of(point, zones: dict[str, np.ndarray]) -> str | None:
    for name, poly in zones.items():
        if cv2.pointPolygonTest(np.float32(poly).reshape(-1, 1, 2), (float(point[0]), float(point[1])), False) >= 0:
            return name
    return None


def view_box(polygon: np.ndarray, width: int, height: int, aspect: float = 16 / 10) -> tuple[int, int, int, int]:
    """Pixel crop that frames a zone with a steady aspect ratio."""
    xs = np.clip(polygon[:, 0], 0, 1) * width
    ys = np.clip(polygon[:, 1], 0, 1) * height
    cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
    w, h = (xs.max() - xs.min()) * 1.06, (ys.max() - ys.min()) * 1.06
    w = max(w, h * aspect, width * 0.25)
    w = min(w, width, height * aspect)
    h = w / aspect
    x1 = int(np.clip(cx - w / 2, 0, width - w))
    y1 = int(np.clip(cy - h / 2, 0, height - h))
    return x1, y1, int(x1 + w), int(y1 + h)
