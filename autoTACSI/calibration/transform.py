import numpy as np
import json
from pathlib import Path

class GalvoTransform:
    """Affine transformation between galvo voltages and pixel coordinates."""
    
    def __init__(self):
        self.matrix = None  # 2x2 matrix
        self.offset = None  # 2x1 vector
        self.fitted = False
    
    def fit(self, voltage_points, pixel_points):
        """
        Compute affine transform using least squares.
        
        Args:
            voltage_points: List of (vx, vy) tuples
            pixel_points: List of (px, py) tuples
        """
        # Convert to numpy arrays
        V = np.array(voltage_points)  # Nx2
        P = np.array(pixel_points)     # Nx2
        
        # Solve: P = V @ M.T + offset
        # Use np.linalg.lstsq or cv2.estimateAffine2D
        # Store in self.matrix (2x2) and self.offset (2,)
        # Set self.fitted = True
        
        # Return mean residual error for validation
    
    def pixel_to_voltage(self, pixel):
        """
        Convert pixel coordinates to galvo voltages.
        
        Args:
            pixel: tuple (px, py) or Position object
            
        Returns:
            tuple: (vx, vy) voltages
        """
        # Handle Position object (has .x and .y attributes)
        # Apply inverse transform: V = (P - offset) @ inv(M).T
        # Return as tuple
    
    def voltage_to_pixel(self, voltage):
        """
        Convert galvo voltages to pixel coordinates.
        
        Args:
            voltage: tuple (vx, vy)
            
        Returns:
            tuple: (px, py) pixels
        """
        # Apply forward transform: P = V @ M.T + offset
        # Return as tuple
    
    def save(self, filepath):
        """Save calibration to JSON file."""
        # Save matrix and offset as lists
        # Format: {'matrix': [[a,b],[c,d]], 'offset': [e,f]}
    
    @classmethod
    def load(cls, filepath):
        """Load calibration from JSON file."""
        # Create instance, load matrix and offset, set fitted=True
        # Return instance