import time
import threading
import signal
import sys
import numpy as np
from pathlib import Path
from .click_selector import ClickSelector
from .transform import GalvoTransform

class CalibrationCoordinator:
    """Manages the calibration workflow with signal handling for safety."""

    def __init__(self, galvo, watch_folder, laser_power=0.02):
        """
        Initialize calibration coordinator.

        Args:
            galvo: GalvoController instance
            watch_folder: Folder where NIS saves images
            laser_power: Laser power for calibration (0.0-1.0, default 0.02 = 2%)
        """
        self.galvo = galvo
        self.watch_folder = Path(watch_folder)
        self.laser_power = laser_power

        # Signal handling for safety
        self._original_sigint = None
        self._original_sigterm = None
        self._original_sighup = None
        self._signal_handlers_installed = False
        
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

    def _signal_handler(self, signum, frame):
        """
        Handle termination signals to ensure safe hardware shutdown.

        CRITICAL: If terminal is closed or process killed during calibration,
        we MUST turn off the laser and center the galvos.
        """
        signal_name = signal.Signals(signum).name
        print(f"\n\n{'!'*60}")
        print(f"!!! SIGNAL RECEIVED: {signal_name} !!!")
        print(f"!!! Emergency shutdown during calibration !!!")
        print(f"{'!'*60}\n")

        try:
            # Turn off laser and center galvos
            self.galvo.stop_continuous()
            print("✓ Laser turned off, galvos centered")
        except Exception as e:
            print(f"✗ Error during stop_continuous: {e}")
            # Fallback: try direct shutdown
            try:
                self.galvo.safety_stop()
                print("✓ Safety stop executed")
            except Exception as e2:
                print(f"✗ Error during safety_stop: {e2}")
                # Last resort: direct DAQ writes
                try:
                    if hasattr(self.galvo, '_laser_task') and self.galvo._laser_task:
                        self.galvo._laser_task.write(0.0)
                    if hasattr(self.galvo, '_galvo_task') and self.galvo._galvo_task:
                        self.galvo._galvo_task.write([0.0, 0.0])
                    print("✓ Emergency hardware reset completed")
                except Exception as e3:
                    print(f"✗ Critical failure in emergency shutdown: {e3}")

        # Restore original signal handlers
        self._uninstall_signal_handlers()

        print("\nExiting due to signal...")
        sys.exit(0)

    def _install_signal_handlers(self):
        """Install signal handlers for safe shutdown."""
        if self._signal_handlers_installed:
            return

        print("  [CalibrationCoordinator] Installing signal handlers for safe shutdown...")
        try:
            self._original_sigint = signal.signal(signal.SIGINT, self._signal_handler)
            self._original_sigterm = signal.signal(signal.SIGTERM, self._signal_handler)
            self._original_sighup = signal.signal(signal.SIGHUP, self._signal_handler)
            self._signal_handlers_installed = True
            print("  [CalibrationCoordinator] ✓ Signal handlers installed (SIGINT, SIGTERM, SIGHUP)")
        except Exception as e:
            print(f"  [CalibrationCoordinator] ⚠ Warning: Could not install signal handlers: {e}")

    def _uninstall_signal_handlers(self):
        """Restore original signal handlers."""
        if not self._signal_handlers_installed:
            return

        try:
            if self._original_sigint is not None:
                signal.signal(signal.SIGINT, self._original_sigint)
            if self._original_sigterm is not None:
                signal.signal(signal.SIGTERM, self._original_sigterm)
            if self._original_sighup is not None:
                signal.signal(signal.SIGHUP, self._original_sighup)
            self._signal_handlers_installed = False
        except Exception as e:
            print(f"  [CalibrationCoordinator] ⚠ Warning: Could not restore signal handlers: {e}")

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
        print("3. Laser will fire at 2% power in each quadrant")
        print("4. Take image when laser is on")
        print("5. Click on laser spot in displayed image")
        print("="*70)
        input("Press Enter when ready to start...")

        # Install signal handlers for safe shutdown during calibration
        self._install_signal_handlers()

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
            # Restore original signal handlers
            self._uninstall_signal_handlers()
    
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
        
        # 2. Turn on laser continuously
        print(f"  Turning on laser at ({voltage[0]:+.2f}V, {voltage[1]:+.2f}V)...")
        self.galvo.start_continuous(voltage[0], voltage[1], self.laser_power)
        
        # 3. Wait for user to take image
        print("  Waiting for image... (take picture in NIS now)")
        success = self._image_event.wait(timeout=60)  # 60 second timeout
        
        # 4. Turn off laser
        self.galvo.stop_continuous()
        
        if not success:
            print("  ERROR: Timeout waiting for image")
            return None
        
        # 5. Display image and get click
        print(f"  Image received: {self._new_image_path}")
        print("  Click on the laser spot in the image...")
        pixel = self.click_selector.get_click_position(self._new_image_path)
        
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