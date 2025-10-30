"""
LiveDebugViewer - Optional real-time matplotlib visualization.

Key features:
- Shows latest image with bot detections
- Overlays stimulation points
- Updates in real-time
- Non-blocking (runs in background)
"""
import time
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Circle
import threading

from .master_coordinator import MasterCoordinator


class LiveDebugViewer:
    """Real-time visualization of detection and stimulation."""
    
    def __init__(self, window_title="autoTACSI Live View"):
        """
        Initialize the live viewer.
        
        Args:
            window_title: Title for the matplotlib window
        """
        self.window_title = window_title
        
        # State
        self.running = False
        self._fig = None
        self._ax = None
        self._image_plot = None
        
        # Data to display
        self._current_image = None
        self._detections = []
        self._stimulation_point = None
        self._target = None
        
        # Thread-safe lock for updating data
        self._lock = threading.Lock()
    
    def start(self):
        """Start the viewer (creates matplotlib window)."""
        if self.running:
            return
        
        # Set up matplotlib for interactive mode
        plt.ion()
        
        # Create figure and axis
        self._fig, self._ax = plt.subplots(figsize=(10, 8))
        self._ax.set_title(self.window_title)
        self._ax.axis('off')
        
        self.running = True
        print("LiveDebugViewer started")
    
    def stop(self):
        """Stop the viewer and close window."""
        if not self.running:
            return
        
        self.running = False
        
        if self._fig:
            plt.close(self._fig)
        
        print("LiveDebugViewer stopped")
    
    def update(self, image, detections=None, stimulation_point=None, target=None):
        """
        Update the display with new data.
        
        Args:
            image: numpy array of the image
            detections: list of detected bots (Microbot objects)
            stimulation_point: (x, y) tuple of where we're stimulating
            target: (x, y) tuple of target position
        """
        if not self.running:
            return
        
        # Update data in thread-safe manner
        with self._lock:
            self._current_image = image
            self._detections = detections if detections else []
            self._stimulation_point = stimulation_point
            self._target = target
        
        # Redraw
        self._draw()
    
    def _draw(self):
        """Internal method to redraw the display."""
        try:
            # Clear axis
            self._ax.clear()
            self._ax.axis('off')
            
            with self._lock:
                # Show image
                if self._current_image is not None:
                    self._ax.imshow(self._current_image, cmap='gray')
                
                # Draw detections (blue circles)
                if self._detections:
                    for bot in self._detections:
                        circle = Circle((bot.center.x, bot.center.y), bot.radius,
                                      fill=False, edgecolor='cyan', linewidth=2)
                        self._ax.add_patch(circle)
                        # Add label
                        self._ax.text(bot.center.x, bot.center.y - bot.radius - 10,
                                    f"Bot", color='cyan', fontsize=10,
                                    ha='center', va='bottom',
                                    bbox=dict(boxstyle='round', facecolor='black', alpha=0.7))
                
                # Draw stimulation point (red cross)
                if self._stimulation_point:
                    x, y = self._stimulation_point
                    self._ax.plot(x, y, 'r+', markersize=20, markeredgewidth=3)
                    self._ax.text(x, y + 20, 'Stim', color='red', fontsize=12,
                                ha='center', va='top',
                                bbox=dict(boxstyle='round', facecolor='black', alpha=0.7))
                
                # Draw target (green circle)
                if self._target:
                    x, y = self._target
                    circle = Circle((x, y), 30, fill=False, 
                                  edgecolor='lime', linewidth=2, linestyle='--')
                    self._ax.add_patch(circle)
                    self._ax.text(x, y - 40, 'Target', color='lime', fontsize=12,
                                ha='center', va='bottom',
                                bbox=dict(boxstyle='round', facecolor='black', alpha=0.7))
            
            # Update display
            self._fig.canvas.draw_idle()
            self._fig.canvas.flush_events()
        
        except Exception as e:
            print(f"Error drawing: {e}")
    
    def set_target(self, target):
        """Update target position without full redraw."""
        with self._lock:
            self._target = target


# Convenience function to integrate with MasterCoordinator
class MasterCoordinatorWithViewer(MasterCoordinator):
    """MasterCoordinator with integrated viewer."""
    
    def __init__(self, detector, controller, galvo, calibration, target,
                 log_folder=None, enable_logging=True, enable_viewer=True):
        """
        Initialize coordinator with optional viewer.
        
        Args:
            ... (same as MasterCoordinator)
            enable_viewer: Whether to show live visualization (default: True)
        """
        super().__init__(detector, controller, galvo, calibration, target,
                        log_folder, enable_logging)
        
        self.viewer = LiveDebugViewer() if enable_viewer else None
    
    def on_new_image(self, image_path):
        """Override to update viewer."""
        if not self.running:
            return
        
        self.frame_count += 1
        start_time = time.time()
        
        try:
            # Load image
            image = self._load_and_delete_image(image_path)
            if image is None:
                return
            
            # Detect bots
            microbots = self.detector.detect(image)
            
            # Calculate stimulation if bot found
            stim_pixel = None
            voltage = None
            
            if microbots:
                bot = microbots[0]
                bot_pos = (bot.center.x, bot.center.y)
                
                stim_pixel = self.controller.calculate_stimulation_point(bot, self.target)
                
                if stim_pixel:
                    voltage = self.calibration.pixel_to_voltage(stim_pixel)
                    self.galvo.stimulate(voltage, duration=100)
                    self.last_stimulation_time = time.time()
                    
                    elapsed = (time.time() - start_time) * 1000
                    self._log(
                        f"Frame {self.frame_count}: Bot at {bot_pos} → "
                        f"Stim at {stim_pixel} ({voltage[0]:.3f}V, {voltage[1]:.3f}V) "
                        f"[{elapsed:.1f}ms]"
                    )
                    
                    if self.log_folder:
                        self._save_log_entry(bot_pos, stim_pixel, voltage, elapsed)
            
            # Update viewer
            if self.viewer:
                target_pos = (self.target.x, self.target.y) if self.target else None
                self.viewer.update(image, microbots, stim_pixel, target_pos)
        
        except Exception as e:
            self._log(f"Frame {self.frame_count}: ERROR - {e}")
    
    def start(self):
        """Start coordinator and viewer."""
        super().start()
        if self.viewer:
            self.viewer.start()
    
    def stop(self):
        """Stop coordinator and viewer."""
        super().stop()
        if self.viewer:
            self.viewer.stop()