# autoTACSI/visualization/overlay.py
"""Visualization utilities for microbot navigation."""
import cv2
import numpy as np
from typing import List, Optional, Tuple
from ..core.types import Position, Microbot


class Visualizer:
    """Handles visualization of detection and control results."""
    
    def __init__(self,
                 microbot_color: Tuple[int, int, int] = (0, 255, 0),
                 target_color: Tuple[int, int, int] = (0, 0, 255),
                 laser_color: Tuple[int, int, int] = (255, 0, 0),
                 line_thickness: int = 2):
        """Initialize visualizer with colors and line thickness."""
        self.microbot_color = microbot_color
        self.target_color = target_color
        self.laser_color = laser_color
        self.line_thickness = line_thickness
    
    def draw_microbot(self, image: np.ndarray, microbot: Microbot) -> np.ndarray:
        """Draw microbot on image."""
        image = image.copy()
        center = (int(microbot.position.x), int(microbot.position.y))
        radius = int(microbot.radius)
        cv2.circle(image, center, radius, self.microbot_color, self.line_thickness)
        cv2.circle(image, center, 3, self.microbot_color, -1)
        return image
    
    def draw_target(self, image: np.ndarray, target: Position, size: int = 10) -> np.ndarray:
        """Draw target position as crosshair."""
        image = image.copy()
        center = (int(target.x), int(target.y))
        cv2.line(image, (center[0] - size, center[1]), (center[0] + size, center[1]),
                self.target_color, self.line_thickness)
        cv2.line(image, (center[0], center[1] - size), (center[0], center[1] + size),
                self.target_color, self.line_thickness)
        return image
    
    def draw_stimulation_point(self, image: np.ndarray, point: Position, radius: int = 5) -> np.ndarray:
        """Draw laser stimulation point."""
        image = image.copy()
        center = (int(point.x), int(point.y))
        cv2.circle(image, center, radius, self.laser_color, -1)
        cv2.circle(image, center, radius + 2, self.laser_color, self.line_thickness)
        return image
    
    def create_overlay(self,
                      image: np.ndarray,
                      microbots: List[Microbot],
                      target: Optional[Position] = None,
                      stimulation_points: Optional[List[Position]] = None) -> np.ndarray:
        """Create complete overlay visualization."""
        if len(image.shape) == 2:
            result = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        else:
            result = image.copy()
        
        for bot in microbots:
            result = self.draw_microbot(result, bot)
        
        if target:
            result = self.draw_target(result, target)
        
        if stimulation_points:
            for point in stimulation_points:
                if point:
                    result = self.draw_stimulation_point(result, point)
        
        cv2.putText(result, f"Detected: {len(microbots)} microbot(s)",
                   (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        
        return result
