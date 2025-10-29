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

        Returns:
            float: Mean residual error in pixels
        """
        # Convert to numpy arrays
        V = np.array(voltage_points)  # Nx2
        P = np.array(pixel_points)     # Nx2

        # Solve: P = V @ M.T + offset
        # Rewrite as: P = [V, 1] @ [M.T, offset.T]
        # Build augmented voltage matrix
        N = V.shape[0]
        V_aug = np.hstack([V, np.ones((N, 1))])  # Nx3

        # Solve for augmented matrix using least squares
        # P = V_aug @ A where A is 3x2 (includes matrix and offset)
        A, residuals, rank, s = np.linalg.lstsq(V_aug, P, rcond=None)

        # Extract matrix and offset
        self.matrix = A[:2, :].T  # 2x2 (first two rows, transposed)
        self.offset = A[2, :]      # 2-element array (last row)
        self.fitted = True

        # Compute mean residual error
        P_pred = V_aug @ A
        errors = np.sqrt(np.sum((P - P_pred)**2, axis=1))
        mean_error = np.mean(errors)

        return mean_error
    
    def pixel_to_voltage(self, pixel):
        """
        Convert pixel coordinates to galvo voltages.

        Args:
            pixel: tuple (px, py) or Position object

        Returns:
            tuple: (vx, vy) voltages
        """
        if not self.fitted:
            raise ValueError("Transform not fitted. Call fit() first.")

        # Handle Position object (has .x and .y attributes)
        if hasattr(pixel, 'x') and hasattr(pixel, 'y'):
            P = np.array([pixel.x, pixel.y])
        else:
            P = np.array(pixel)

        # Apply inverse transform: V = (P - offset) @ inv(M.T)
        # Since P = V @ M.T + offset, we have:
        # P - offset = V @ M.T
        # (P - offset) @ inv(M.T) = V
        M_T_inv = np.linalg.inv(self.matrix.T)
        V = (P - self.offset) @ M_T_inv

        return tuple(V)
    
    def voltage_to_pixel(self, voltage):
        """
        Convert galvo voltages to pixel coordinates.

        Args:
            voltage: tuple (vx, vy)

        Returns:
            tuple: (px, py) pixels
        """
        if not self.fitted:
            raise ValueError("Transform not fitted. Call fit() first.")

        # Apply forward transform: P = V @ M.T + offset
        V = np.array(voltage)
        P = V @ self.matrix.T + self.offset

        return tuple(P)
    
    def save(self, filepath):
        """Save calibration to JSON file."""
        if not self.fitted:
            raise ValueError("Transform not fitted. Call fit() first.")

        data = {
            'matrix': self.matrix.tolist(),
            'offset': self.offset.tolist()
        }

        filepath = Path(filepath)
        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)

        print(f"Transform saved to {filepath}")
    
    @classmethod
    def load(cls, filepath):
        """Load calibration from JSON file."""
        filepath = Path(filepath)
        with open(filepath, 'r') as f:
            data = json.load(f)

        # Create instance
        transform = cls()
        transform.matrix = np.array(data['matrix'])
        transform.offset = np.array(data['offset'])
        transform.fitted = True

        return transform