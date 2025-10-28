# autoTACSI/core/detector.py
"""Microbot detection in microscopy images."""
import cv2
import numpy as np
from typing import List, Optional
from .types import Position, Microbot


class MicrobotDetector:
    """Detects microbots in fluorescence/brightfield images."""
    
    def __init__(self, 
                 method: str = 'blob',
                 min_radius: int = 5,
                 max_radius: int = 50,
                 threshold_value: Optional[float] = None):
        """Initialize detector with specified method and parameters."""
        self.method = method
        self.min_radius = min_radius
        self.max_radius = max_radius
        self.threshold_value = threshold_value
        
        if method == 'blob':
            params = cv2.SimpleBlobDetector_Params()
            params.filterByArea = True
            params.minArea = np.pi * min_radius**2
            params.maxArea = np.pi * max_radius**2
            params.filterByCircularity = True
            params.minCircularity = 0.7
            params.filterByConvexity = True
            params.minConvexity = 0.8
            self.blob_detector = cv2.SimpleBlobDetector_create(params)
    
    def detect(self, image: np.ndarray) -> List[Microbot]:
        """Detect microbots in image."""
        if len(image.shape) == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image.copy()
        
        # Convert 16-bit images to 8-bit (common with fluorescence microscopy)
        if gray.dtype == np.uint16:
            # Scale from 16-bit (0-65535) to 8-bit (0-255)
            gray = (gray / 256).astype(np.uint8)
        
        if self.method == 'blob':
            return self._detect_blob(gray)
        elif self.method == 'contour':
            return self._detect_contour(gray)
        elif self.method == 'hough':
            return self._detect_hough(gray)
        else:
            raise ValueError(f"Unknown method: {self.method}")
    
    def _detect_blob(self, gray: np.ndarray) -> List[Microbot]:
        if np.mean(gray) > 127:
            gray = 255 - gray
        keypoints = self.blob_detector.detect(gray)
        microbots = []
        for kp in keypoints:
            center = Position(x=kp.pt[0], y=kp.pt[1])
            radius = kp.size / 2
            microbots.append(Microbot(center=center, radius=radius))
        return microbots
    
    def _detect_contour(self, gray: np.ndarray) -> List[Microbot]:
        if self.threshold_value is not None:
            _, binary = cv2.threshold(gray, self.threshold_value, 255, cv2.THRESH_BINARY)
        else:
            _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        microbots = []
        for contour in contours:
            (x, y), radius = cv2.minEnclosingCircle(contour)
            if self.min_radius <= radius <= self.max_radius:
                area = cv2.contourArea(contour)
                perimeter = cv2.arcLength(contour, True)
                if perimeter > 0:
                    circularity = 4 * np.pi * area / (perimeter * perimeter)
                    if circularity > 0.7:
                        center = Position(x=x, y=y)
                        microbots.append(Microbot(center=center, radius=radius, confidence=circularity))
        return microbots
    
    def _detect_hough(self, gray: np.ndarray) -> List[Microbot]:
        blurred = cv2.GaussianBlur(gray, (9, 9), 2)
        circles = cv2.HoughCircles(
            blurred, cv2.HOUGH_GRADIENT, dp=1,
            minDist=self.min_radius * 2,
            param1=50, param2=30,
            minRadius=self.min_radius,
            maxRadius=self.max_radius
        )
        microbots = []
        if circles is not None:
            circles = np.uint16(np.around(circles))
            for circle in circles[0, :]:
                center = Position(x=float(circle[0]), y=float(circle[1]))
                radius = float(circle[2])
                microbots.append(Microbot(center=center, radius=radius))
        return microbots