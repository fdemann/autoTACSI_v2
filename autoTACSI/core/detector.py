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
                 threshold_value: Optional[float] = None,
                 circularity_threshold: float = 0.5,
                 debug_mode: bool = False):
        """Initialize detector with specified method and parameters."""
        self.method = method
        self.min_radius = min_radius
        self.max_radius = max_radius
        self.threshold_value = threshold_value
        self.circularity_threshold = circularity_threshold
        self.debug_mode = debug_mode
        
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
            # Take upper 8 bits by right-shifting (fast method for 16->8 bit conversion)
            gray = (gray >> 8).astype(np.uint8)
        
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

        if self.debug_mode:
            print(f"[DEBUG] Found {len(contours)} contour(s) in binary image")

        microbots = []
        rejected_count = 0
        for i, contour in enumerate(contours):
            (x, y), radius = cv2.minEnclosingCircle(contour)
            area = cv2.contourArea(contour)
            perimeter = cv2.arcLength(contour, True)
            
            # Calculate circularity
            circularity = 0
            if perimeter > 0:
                circularity = 4 * np.pi * area / (perimeter * perimeter)

            if self.debug_mode:
                print(f"[DEBUG] Contour {i}: center=({x:.1f},{y:.1f}), radius={radius:.1f}px, "
                      f"circularity={circularity:.3f}, area={area:.1f}")

            # Check radius
            if not (self.min_radius <= radius <= self.max_radius):
                rejected_count += 1
                if self.debug_mode:
                    print(f"  → REJECTED: radius out of range (need {self.min_radius}-{self.max_radius}px)")
                continue
            
            # Check circularity
            if circularity > self.circularity_threshold:
                center = Position(x=x, y=y)
                microbots.append(Microbot(center=center, radius=radius, confidence=circularity))
                if self.debug_mode:
                    print(f"  → ACCEPTED ✓")
            else:
                rejected_count += 1
                if self.debug_mode:
                    print(f"  → REJECTED: circularity too low (need >{self.circularity_threshold})")
        
        if self.debug_mode and rejected_count > 0 and len(microbots) == 0:
            print(f"[DEBUG] All {rejected_count} contour(s) were rejected.")
            print(f"[DEBUG] Try: lower threshold, increase radius range, or use 'blob' method")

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