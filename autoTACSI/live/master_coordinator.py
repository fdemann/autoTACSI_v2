# autoTACSI/live/control_loop.py (THE ORCHESTRATOR)
class MasterCoordinator:
    """Coordinates detection, calculation, and stimulation."""
    
    def __init__(self, detector, controller, galvo, calibration, target):
        self.detector = detector
        self.controller = controller
        self.galvo = galvo
        self.calibration = calibration
        self.target = target
        self.running = False
    
    def on_new_image(self, image_path):
        """Called when file watcher detects new image."""
        # 1. Load image
        image = load_image(image_path)
        
        # 2. Detect bots
        microbots = self.detector.detect(image)
        
        if not microbots:
            return
        
        # 3. Calculate where to stimulate (pixel coordinates)
        bot = microbots[0]  # First bot for now
        stim_pixel = self.controller.calculate_stimulation_point(bot, self.target)
        
        if stim_pixel is None:
            return  # Already at target
        
        # 4. Convert pixels to galvo voltages
        voltage = self.calibration.pixel_to_voltage(stim_pixel)
        
        # 5. Stimulate!
        self.galvo.stimulate(voltage, duration=100)  # 100ms pulse
        
        # 6. Log/save data
        self._log_action(bot, stim_pixel, voltage)
    
    def start(self):
        """Start the control loop."""
        self.running = True
    
    def stop(self):
        """Stop the control loop."""
        self.running = False
        self.galvo.safety_stop()


# autoTACSI/live/file_watcher.py (FOLDER MONITOR)
class FileWatcher:
    """Monitors folder for new images, calls callback."""
    
    def __init__(self, folder, callback, pattern="*.tif"):
        self.folder = folder
        self.callback = callback  # Function to call on new file
        self.pattern = pattern
    
    def start(self):
        """Start watching folder."""
        # When new file appears: callback(filepath)
    
    def stop(self):
        """Stop watching."""


# autoTACSI/hardware/galvo_controller.py (HARDWARE INTERFACE)
class GalvoController:
    """Interface to galvo/laser hardware."""
    
    def move_to(self, voltage_x, voltage_y):
        """Move galvo to position (doesn't stimulate)."""
        pass
    
    def stimulate(self, voltage, duration=100):
        """Stimulate at position for duration (ms)."""
        pass
    
    def safety_stop(self):
        """Emergency stop - move to safe position."""
        pass


# scripts/run_live_control.py (LIGHTWEIGHT STARTUP)
from autoTACSI.core import MicrobotDetector, StimulationController, Position
from autoTACSI.hardware import GalvoController, Calibration
from autoTACSI.live import FileWatcher, MasterCoordinator

# Load configuration
detector = MicrobotDetector(method='contour', min_radius=30, max_radius=60, threshold=150)
controller = StimulationController()
galvo = GalvoController(device='Dev1')
calibration = Calibration.load('configs/calibration.yaml')
target = Position(x=500, y=500)

# Create control loop
loop = MasterCoordinator(detector, controller, galvo, calibration, target)

# Create file watcher that calls loop.on_new_image
watcher = FileWatcher('/path/to/nis/output', loop.on_new_image)

# Start everything
loop.start()
watcher.start()

print("Live control running! Press Ctrl+C to stop.")
try:
    while True:
        time.sleep(0.1)
except KeyboardInterrupt:
    watcher.stop()
    loop.stop()
    print("Stopped.")