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
            # Normalize 16-bit range to 8-bit by rescaling
            # This handles images with values in any part of the 16-bit range
            gray_min = gray.min()
            gray_max = gray.max()
            if gray_max > gray_min:
                gray = ((gray - gray_min) / (gray_max - gray_min) * 255).astype(np.uint8)
            else:
                gray = np.zeros_like(gray, dtype=np.uint8)

        if self.method == 'blob':
            return self._detect_blob(gray)
        elif self.method == 'contour':
            return self._detect_contour(gray)
        elif self.method == 'hough':
            return self._detect_hough(gray)
        else:
            raise ValueError(f"Unknown method: {self.method}")

    # ==================== Parameter Setters (for live tuning) ====================

    def set_method(self, method: str):
        """
        Change detection method.

        Args:
            method: Detection method ('blob', 'contour', or 'hough')

        Raises:
            ValueError: If method is not recognized
        """
        if method not in ['blob', 'contour', 'hough']:
            raise ValueError(f"Invalid method: {method}. Must be 'blob', 'contour', or 'hough'.")

        old_method = self.method
        self.method = method

        # If switching to blob, need to create blob detector
        if method == 'blob' and old_method != 'blob':
            self._recreate_blob_detector()

    def set_radius_range(self, min_radius: int, max_radius: int):
        """
        Update radius range for detection.

        Args:
            min_radius: Minimum microbot radius in pixels
            max_radius: Maximum microbot radius in pixels

        Raises:
            ValueError: If min >= max or values are negative
        """
        if min_radius >= max_radius:
            raise ValueError(f"min_radius ({min_radius}) must be less than max_radius ({max_radius})")
        if min_radius < 1:
            raise ValueError(f"min_radius must be positive (got {min_radius})")

        self.min_radius = min_radius
        self.max_radius = max_radius

        # If using blob method, need to recreate detector with new radii
        if self.method == 'blob':
            self._recreate_blob_detector()

    def set_min_radius(self, min_radius: int):
        """Update minimum radius."""
        self.set_radius_range(min_radius, self.max_radius)

    def set_max_radius(self, max_radius: int):
        """Update maximum radius."""
        self.set_radius_range(self.min_radius, max_radius)

    def set_threshold(self, threshold_value: Optional[float]):
        """
        Update threshold value (for contour method).

        Args:
            threshold_value: Threshold value (0-255), or None for auto (Otsu)

        Raises:
            ValueError: If threshold is out of range
        """
        if threshold_value is not None:
            if not (0 <= threshold_value <= 255):
                raise ValueError(f"Threshold must be 0-255 (got {threshold_value})")

        self.threshold_value = threshold_value

    def set_circularity_threshold(self, circularity_threshold: float):
        """
        Update circularity threshold (for contour method).

        Args:
            circularity_threshold: Minimum circularity (0.0-1.0)

        Raises:
            ValueError: If circularity is out of range
        """
        if not (0.0 <= circularity_threshold <= 1.0):
            raise ValueError(f"Circularity threshold must be 0.0-1.0 (got {circularity_threshold})")

        self.circularity_threshold = circularity_threshold

    def _recreate_blob_detector(self):
        """Recreate blob detector with current parameters (internal use)."""
        params = cv2.SimpleBlobDetector_Params()
        params.filterByArea = True
        params.minArea = np.pi * self.min_radius**2
        params.maxArea = np.pi * self.max_radius**2
        params.filterByCircularity = True
        params.minCircularity = 0.7
        params.filterByConvexity = True
        params.minConvexity = 0.8
        self.blob_detector = cv2.SimpleBlobDetector_create(params)
    
    def _detect_blob(self, gray: np.ndarray) -> List[Microbot]:
        if np.mean(gray) > 127:
            gray = 255 - gray
        keypoints = self.blob_detector.detect(gray)
        microbots = []
        for kp in keypoints:
            position = Position(x=kp.pt[0], y=kp.pt[1])
            radius = kp.size / 2
            microbots.append(Microbot(position=position, radius=radius))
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
                print(f"[DEBUG] Contour {i}: position=({x:.1f},{y:.1f}), radius={radius:.1f}px, "
                      f"circularity={circularity:.3f}, area={area:.1f}")

            # Check radius
            if not (self.min_radius <= radius <= self.max_radius):
                rejected_count += 1
                if self.debug_mode:
                    print(f"  → REJECTED: radius out of range (need {self.min_radius}-{self.max_radius}px)")
                continue

            # Check circularity
            if circularity > self.circularity_threshold:
                position = Position(x=x, y=y)
                microbots.append(Microbot(position=position, radius=radius, confidence=circularity))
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
                position = Position(x=float(circle[0]), y=float(circle[1]))
                radius = float(circle[2])
                microbots.append(Microbot(position=position, radius=radius))
        return microbots