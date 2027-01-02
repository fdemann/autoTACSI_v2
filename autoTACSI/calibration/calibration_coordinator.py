import time
import threading
import os
import numpy as np
from pathlib import Path
from .click_selector import ClickSelector
from .transform import GalvoTransform

class CalibrationCoordinator:
    """
    Manages the calibration workflow.

    Signal handling for hardware safety is now provided automatically by
    GalvoController at the hardware level - no application-level handling needed.
    """

    def __init__(self, galvo, watch_folder, laser_power=0.02, delete_images_after_use=False,
                 interactive_prompt=True):
        """
        Initialize calibration coordinator.

        Args:
            galvo: GalvoController instance
            watch_folder: Folder where NIS saves images
            laser_power: Laser power for calibration (0.0-1.0, default 0.02 = 2%)
            delete_images_after_use: If True, delete calibration images after processing.
                                    Default False to preserve images for review.
            interactive_prompt: If True, show terminal prompt before starting (default True).
                               Set to False when using GUI dialogs for confirmation.
        """
        self.galvo = galvo
        self.watch_folder = Path(watch_folder)
        self.laser_power = laser_power
        self.delete_images_after_use = delete_images_after_use
        self.interactive_prompt = interactive_prompt

        # Calibration points in each quadrant
        self.test_voltages = [
            (0.4, 0.4),    # Top-right
            (-0.4, 0.4),   # Top-left
            (-0.4, -0.4),  # Bottom-left
            (0.4, -0.4)    # Bottom-right
        ]

        self.calibration_points = []  # Will store [(voltage, pixel), ...]
        self.click_selector = ClickSelector()

        # For waiting on images
        self._new_image_path = None
        self._image_event = threading.Event()
        self._cancelled = False

    def cancel(self):
        """Stop waiting for an image and turn the laser off. Callable from any thread."""
        self._cancelled = True
        self._image_event.set()

    def run_calibration(self):
        """
        Run full calibration sequence.

        Returns:
            GalvoTransform: Fitted transformation
        """
        print("="*70)
        print("GALVO CALIBRATION")
        print("="*70)
        print("Instructions:")
        print("1. Remove filter so laser is visible on camera")
        print("2. Set NIS to save images to:", self.watch_folder)
        print(f"3. Laser will fire at {self.laser_power:.1%} power in each quadrant")
        print("4. Take image when laser is on")
        print("5. Click on laser spot in displayed image")
        print("="*70)

        # Only show interactive prompt if requested (CLI mode)
        # GUI mode skips this since it already has confirmation dialogs
        if self.interactive_prompt:
            input("Press Enter when ready to start...")

        # Signal handling is provided automatically by GalvoController

        # Start file watcher
        from autoTACSI.live import FileWatcher
        watcher = FileWatcher(
            folder=str(self.watch_folder),
            callback=self._on_calibration_image,
            pattern="*.tif",
            skip_existing=True,
            recursive=True
        )
        watcher.start()
        
        try:
            # Calibrate each point
            for i, voltage in enumerate(self.test_voltages, 1):
                print(f"\n--- Point {i}/4: Voltage ({voltage[0]:+.2f}V, {voltage[1]:+.2f}V) ---")
                pixel = self._calibrate_one_point(voltage)
                if pixel is None:
                    print("Calibration cancelled")
                    return None
                self.calibration_points.append((voltage, pixel))
                print(f"✓ Recorded: Voltage {voltage} → Pixel {pixel}")
            
            # Compute transformation
            print("\n" + "="*70)
            print("Computing transformation...")
            transform = self._compute_transform()
            
            # Validate
            self._validate_transform(transform)
            
            # Save
            output_path = Path("calibration.json")
            transform.save(output_path)
            print(f"\n✓ Calibration saved to: {output_path}")
            print("="*70)
            
            return transform

        finally:
            watcher.stop()
    
    def _calibrate_one_point(self, voltage):
        """
        Calibrate single point.
        
        Args:
            voltage: tuple (vx, vy)
            
        Returns:
            tuple: (px, py) or None if cancelled
        """
        # 1. Clear event
        self._image_event.clear()
        self._new_image_path = None
        if self._cancelled:
            return None
        
        # 2. Turn on laser continuously
        print(f"  Turning on laser at ({voltage[0]:+.2f}V, {voltage[1]:+.2f}V)...")
        try:
            self.galvo.start_continuous(voltage[0], voltage[1], self.laser_power)

            # 3. Wait for user to take image
            print("  Waiting for image... (take picture in NIS now)")
            success = self._image_event.wait(timeout=60)  # 60 second timeout
        finally:
            # 4. Turn off laser, whatever happened above
            self.galvo.stop_continuous()

        if self._cancelled:
            return None

        if not success:
            print("  ERROR: Timeout waiting for image")
            return None
        
        # 5. Display image and get click
        print(f"  Image received: {self._new_image_path}")
        print("  Click on the laser spot in the image...")
        pixel = self.click_selector.get_click_position(self._new_image_path)

        # 6. Delete image if requested
        if self.delete_images_after_use and pixel is not None:
            try:
                os.remove(self._new_image_path)
                print(f"  Deleted calibration image: {Path(self._new_image_path).name}")
            except Exception as e:
                print(f"  Warning: Could not delete {Path(self._new_image_path).name}: {e}")

        return pixel
    
    def _on_calibration_image(self, image_path):
        """Callback when file watcher detects new image."""
        self._new_image_path = image_path
        self._image_event.set()
    
    def _compute_transform(self):
        """Compute affine transformation from calibration points."""
        voltage_points = [v for v, p in self.calibration_points]
        pixel_points = [p for v, p in self.calibration_points]
        
        transform = GalvoTransform()
        error = transform.fit(voltage_points, pixel_points)
        
        print(f"  Mean fitting error: {error:.2f} pixels")
        return transform
    
    def _validate_transform(self, transform):
        """Validate transformation quality."""
        print("\nValidation:")
        errors = []
        for voltage, actual_pixel in self.calibration_points:
            predicted_pixel = transform.voltage_to_pixel(voltage)
            error = np.sqrt(
                (predicted_pixel[0] - actual_pixel[0])**2 +
                (predicted_pixel[1] - actual_pixel[1])**2
            )
            errors.append(error)
            print(f"  {voltage} → Actual: {actual_pixel}, "
                  f"Predicted: ({predicted_pixel[0]:.1f}, {predicted_pixel[1]:.1f}), "
                  f"Error: {error:.2f} px")
        
        mean_error = np.mean(errors)
        max_error = np.max(errors)
        
        print(f"\nMean error: {mean_error:.2f} pixels")
        print(f"Max error: {max_error:.2f} pixels")
        
        if mean_error > 10:
            print("⚠ WARNING: High calibration error (>10 pixels)")
        else:
            print("✓ Calibration quality: Good")