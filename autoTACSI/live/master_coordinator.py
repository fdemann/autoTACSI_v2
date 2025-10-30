"""
MasterCoordinator - Orchestrates detection, calculation, and stimulation.

Key features:
- Loads image and deletes file immediately after loading
- Detects bots, calculates stimulation point, converts to voltage
- Triggers hardware stimulation
- Logs all actions
- Robust error handling
"""
import os
import time
from pathlib import Path
from datetime import datetime
import numpy as np
from PIL import Image


class MasterCoordinator:
    """Coordinates detection, calculation, and stimulation."""
    
    def __init__(self, detector, controller, galvo, calibration, target, 
                 log_folder=None, enable_logging=True):
        """
        Initialize the master coordinator.
        
        Args:
            detector: MicrobotDetector instance
            controller: StimulationController instance
            galvo: GalvoController instance
            calibration: Calibration instance (pixel <-> voltage conversion)
            target: Target position (Position object with x, y)
            log_folder: Where to save logs (default: None = don't save)
            enable_logging: Whether to print log messages (default: True)
        """
        self.detector = detector
        self.controller = controller
        self.galvo = galvo
        self.calibration = calibration
        self.target = target
        self.log_folder = Path(log_folder) if log_folder else None
        self.enable_logging = enable_logging
        
        # State
        self.running = False
        self.frame_count = 0
        self.last_stimulation_time = None
        
        # Create log folder if needed
        if self.log_folder:
            self.log_folder.mkdir(parents=True, exist_ok=True)
    
    def on_new_image(self, image_path):
        """
        Called when file watcher detects new image.
        This is the main control loop entry point.
        
        Args:
            image_path: Path to the new image file
        """
        if not self.running:
            return
        
        self.frame_count += 1
        start_time = time.time()
        
        try:
            # 1. Load image (and delete file immediately after)
            image = self._load_and_delete_image(image_path)
            if image is None:
                return
            
            # 2. Detect bots
            microbots = self.detector.detect(image)
            
            if not microbots:
                self._log(f"Frame {self.frame_count}: No bots detected")
                return
            
            # 3. Use first bot for now (later: could select closest to target)
            bot = microbots[0]
            bot_pos = (bot.center.x, bot.center.y)
            
            # 4. Calculate where to stimulate (pixel coordinates)
            stim_pixel = self.controller.calculate_stimulation_point(
                bot, self.target
            )
            
            if stim_pixel is None:
                self._log(f"Frame {self.frame_count}: Bot at target, no stimulation needed")
                return
            
            # 5. Convert pixels to galvo voltages
            voltage = self.calibration.pixel_to_voltage(stim_pixel)
            
            # 6. Stimulate!
            self.galvo.stimulate(voltage, duration=100)  # 100ms pulse
            self.last_stimulation_time = time.time()
            
            # 7. Log success
            elapsed = (time.time() - start_time) * 1000  # ms
            self._log(
                f"Frame {self.frame_count}: Bot at {bot_pos} → "
                f"Stim at {stim_pixel} ({voltage[0]:.3f}V, {voltage[1]:.3f}V) "
                f"[{elapsed:.1f}ms]"
            )
            
            # 8. Save detailed log if folder specified
            if self.log_folder:
                self._save_log_entry(bot_pos, stim_pixel, voltage, elapsed)
        
        except Exception as e:
            self._log(f"Frame {self.frame_count}: ERROR - {e}")
    
    def _load_and_delete_image(self, image_path):
        """
        Load image and immediately delete the file.
        
        Args:
            image_path: Path to image file
            
        Returns:
            numpy array or None if loading failed
        """
        try:
            # Load image
            img = Image.open(image_path)
            image_array = np.array(img)
            
            # Delete file immediately after loading
            os.remove(image_path)
            
            return image_array
        
        except Exception as e:
            self._log(f"Error loading/deleting {image_path}: {e}")
            # Try to delete anyway
            try:
                if os.path.exists(image_path):
                    os.remove(image_path)
            except:
                pass
            return None
    
    def _log(self, message):
        """Print log message if logging enabled."""
        if self.enable_logging:
            timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            print(f"[{timestamp}] {message}")
    
    def _save_log_entry(self, bot_pos, stim_pixel, voltage, elapsed_ms):
        """Save detailed log entry to file."""
        try:
            log_file = self.log_folder / "stimulation_log.csv"
            
            # Create header if file doesn't exist
            if not log_file.exists():
                with open(log_file, 'w') as f:
                    f.write("timestamp,frame,bot_x,bot_y,stim_x,stim_y,voltage_x,voltage_y,elapsed_ms\n")
            
            # Append entry
            with open(log_file, 'a') as f:
                timestamp = datetime.now().isoformat()
                f.write(f"{timestamp},{self.frame_count},{bot_pos[0]},{bot_pos[1]},"
                       f"{stim_pixel[0]},{stim_pixel[1]},{voltage[0]:.4f},{voltage[1]:.4f},"
                       f"{elapsed_ms:.2f}\n")
        
        except Exception as e:
            self._log(f"Error saving log entry: {e}")
    
    def start(self):
        """Start the control loop."""
        if self.running:
            return
        
        self.running = True
        self.frame_count = 0
        self._log("MasterCoordinator started")
    
    def stop(self):
        """Stop the control loop."""
        if not self.running:
            return
        
        self.running = False
        self.galvo.safety_stop()
        self._log(f"MasterCoordinator stopped (processed {self.frame_count} frames)")
    
    def get_stats(self):
        """Get current statistics."""
        return {
            'frame_count': self.frame_count,
            'running': self.running,
            'last_stimulation': self.last_stimulation_time
        }