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
        V = np.array(voltage_points, dtype=float)  # Nx2
        P = np.array(pixel_points, dtype=float)    # Nx2

        if len(V) < 3:
            raise ValueError("Need at least 3 calibration points")

        # Solve affine transformation: P = V @ M.T + offset
        # This can be rewritten as: P = [V, 1] @ [M.T, offset.T].T
        # We'll solve for M and offset separately using least squares

        # Add column of ones for the affine offset
        V_homogeneous = np.column_stack([V, np.ones(len(V))])  # Nx3

        # Solve for x-coordinates: px = [vx, vy, 1] @ [mx0, mx1, ox]
        coeffs_x, residuals_x, _, _ = np.linalg.lstsq(V_homogeneous, P[:, 0], rcond=None)

        # Solve for y-coordinates: py = [vx, vy, 1] @ [my0, my1, oy]
        coeffs_y, residuals_y, _, _ = np.linalg.lstsq(V_homogeneous, P[:, 1], rcond=None)

        # Extract matrix and offset
        # M = [[mx0, mx1],
        #      [my0, my1]]
        # offset = [ox, oy]
        self.matrix = np.array([coeffs_x[:2], coeffs_y[:2]])  # 2x2
        self.offset = np.array([coeffs_x[2], coeffs_y[2]])    # 2

        self.fitted = True

        # Compute mean residual error
        predicted = self._apply_forward(V)
        errors = np.sqrt(np.sum((predicted - P)**2, axis=1))
        mean_error = np.mean(errors)

        return mean_error

    def _apply_forward(self, voltage_array):
        """Apply forward transform to voltage array (Nx2)."""
        if not self.fitted:
            raise RuntimeError("Transform not fitted yet")
        # P = V @ M.T + offset
        return voltage_array @ self.matrix.T + self.offset

    def _apply_inverse(self, pixel_array):
        """Apply inverse transform to pixel array (Nx2)."""
        if not self.fitted:
            raise RuntimeError("Transform not fitted yet")
        # V = (P - offset) @ inv(M.T) = (P - offset) @ inv(M).T
        M_inv = np.linalg.inv(self.matrix)
        return (pixel_array - self.offset) @ M_inv.T

    def pixel_to_voltage(self, pixel):
        """
        Convert pixel coordinates to galvo voltages.

        Args:
            pixel: tuple (px, py) or Position object with .x and .y attributes

        Returns:
            tuple: (vx, vy) voltages
        """
        # Handle Position object (has .x and .y attributes)
        if hasattr(pixel, 'x') and hasattr(pixel, 'y'):
            pixel_array = np.array([[pixel.x, pixel.y]])
        else:
            pixel_array = np.array([pixel])

        voltage_array = self._apply_inverse(pixel_array)
        return tuple(voltage_array[0])

    def voltage_to_pixel(self, voltage):
        """
        Convert galvo voltages to pixel coordinates.

        Args:
            voltage: tuple (vx, vy)

        Returns:
            tuple: (px, py) pixels
        """
        voltage_array = np.array([voltage])
        pixel_array = self._apply_forward(voltage_array)
        return tuple(pixel_array[0])

    def save(self, filepath):
        """
        Save calibration to JSON file.

        Args:
            filepath: Path to save calibration file
        """
        if not self.fitted:
            raise RuntimeError("Cannot save unfitted transform")

        filepath = Path(filepath)

        data = {
            'matrix': self.matrix.tolist(),
            'offset': self.offset.tolist(),
            'fitted': True
        }

        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)

    @classmethod
    def load(cls, filepath):
        """
        Load calibration from JSON file.

        Args:
            filepath: Path to calibration file

        Returns:
            GalvoTransform: Loaded transform instance
        """
        filepath = Path(filepath)

        if not filepath.exists():
            raise FileNotFoundError(f"Calibration file not found: {filepath}")

        with open(filepath, 'r') as f:
            data = json.load(f)

        # Create instance and populate
        instance = cls()
        instance.matrix = np.array(data['matrix'])
        instance.offset = np.array(data['offset'])
        instance.fitted = data.get('fitted', True)

        return instance