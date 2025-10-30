#!/usr/bin/env python3
"""
Live Detection Test - Saves annotated images to folder (NO VIEWER)

This script tests detection and saves annotated images to output folder:
- File watcher monitors NIS output folder
- Detects microbots in each new image
- Saves annotated images showing detections
- Logs detection results
- NO real-time matplotlib viewer (more reliable!)

Usage:
    python test_live_detection_save.py --folder C:\Data\nis_input --output C:\Data\detection_output
"""
import argparse
import time
from pathlib import Path
from datetime import datetime
import numpy as np
from PIL import Image
import cv2

# NOTE: These imports assume autoTACSI is installed or PYTHONPATH is set
from autoTACSI.core import MicrobotDetector, StimulationController, Position
from autoTACSI.live import FileWatcher


class DetectionCoordinatorSaveImages:
    """Detection coordinator that saves annotated images instead of showing viewer."""
    
    def __init__(self, detector, controller=None, target=None, 
                 output_folder=None, enable_logging=True, log_folder=None):
        """
        Initialize detection coordinator.
        
        Args:
            detector: MicrobotDetector instance
            controller: StimulationController (optional)
            target: Target position (optional)
            output_folder: Where to save annotated images
            enable_logging: Print log messages
            log_folder: Where to save CSV log (optional)
        """
        self.detector = detector
        self.controller = controller
        self.target = target
        self.enable_logging = enable_logging
        self.output_folder = Path(output_folder) if output_folder else Path("detection_output")
        self.log_folder = Path(log_folder) if log_folder else None
        
        # State
        self.running = False
        self.frame_count = 0
        self.detection_count = 0
        self.last_detection_time = None
        
        # Create output folder
        self.output_folder.mkdir(parents=True, exist_ok=True)
        
        # Create log folder if needed
        if self.log_folder:
            self.log_folder.mkdir(parents=True, exist_ok=True)
            self._create_log_file()
    
    def _create_log_file(self):
        """Create CSV log file with header."""
        log_file = self.log_folder / "detection_log.csv"
        if not log_file.exists():
            with open(log_file, 'w') as f:
                f.write("timestamp,frame,num_bots,bot_x,bot_y,bot_radius,stim_x,stim_y\n")
    
    def on_new_image(self, image_path):
        """
        Called when file watcher detects new image.
        
        Args:
            image_path: Path to the new image file
        """
        if not self.running:
            return
        
        self.frame_count += 1
        start_time = time.time()
        
        try:
            # 1. Load image (and delete file immediately)
            image = self._load_and_delete_image(image_path)
            if image is None:
                return
            
            # 2. Detect bots
            microbots = self.detector.detect(image)
            
            # 3. Calculate stimulation point if bot found
            stim_pixel = None
            if microbots:
                self.detection_count += 1
                self.last_detection_time = time.time()
                
                bot = microbots[0]  # First bot
                bot_pos = (bot.center.x, bot.center.y)
                
                # Calculate where we WOULD stimulate
                if self.controller and self.target:
                    stim_pixel = self.controller.calculate_stimulation_point(
                        bot, self.target
                    )
                
                # Log
                elapsed = (time.time() - start_time) * 1000  # ms
                self._log(
                    f"Frame {self.frame_count}: Detected bot at ({bot_pos[0]:.0f},{bot_pos[1]:.0f}), "
                    f"radius={bot.radius:.1f}px"
                    + (f" → Would stim at ({stim_pixel[0]:.0f},{stim_pixel[1]:.0f})" if stim_pixel else "")
                    + f" [{elapsed:.1f}ms]"
                )
                
                # Save to CSV
                if self.log_folder:
                    self._save_log_entry(bot, stim_pixel)
            
            else:
                elapsed = (time.time() - start_time) * 1000
                self._log(f"Frame {self.frame_count}: No bots detected [{elapsed:.1f}ms]")
            
            # 4. Save annotated image
            self._save_annotated_image(image, microbots, stim_pixel)
        
        except Exception as e:
            self._log(f"Frame {self.frame_count}: ERROR - {e}")
            import traceback
            traceback.print_exc()
    
    def _load_and_delete_image(self, image_path):
        """Load image and immediately delete the file."""
        try:
            # Load image
            img = Image.open(image_path)
            image_array = np.array(img)
            
            # Delete file immediately after loading
            import os
            os.remove(image_path)
            
            return image_array
        
        except Exception as e:
            self._log(f"Error loading/deleting {image_path}: {e}")
            # Try to delete anyway
            try:
                import os
                if os.path.exists(image_path):
                    os.remove(image_path)
            except:
                pass
            return None
    
    def _save_annotated_image(self, image, microbots, stim_pixel):
        """Save image with annotations to output folder."""
        try:
            # Convert to color if grayscale
            if len(image.shape) == 2:
                annotated = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
            else:
                annotated = image.copy()
            
            # Draw detected bots (blue circles)
            for bot in microbots:
                center = (int(bot.center.x), int(bot.center.y))
                radius = int(bot.radius)
                cv2.circle(annotated, center, radius, (255, 0, 0), 2)  # Blue circle
                cv2.putText(annotated, "Bot", (center[0]-20, center[1]-radius-10),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 0), 2)
            
            # Draw stimulation point (red cross)
            if stim_pixel:
                x, y = int(stim_pixel[0]), int(stim_pixel[1])
                size = 20
                cv2.line(annotated, (x-size, y), (x+size, y), (0, 0, 255), 3)  # Red
                cv2.line(annotated, (x, y-size), (x, y+size), (0, 0, 255), 3)
                cv2.putText(annotated, "Stim", (x+10, y-10),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2)
            
            # Draw target (green circle)
            if self.target:
                center = (int(self.target.x), int(self.target.y))
                cv2.circle(annotated, center, 30, (0, 255, 0), 2)  # Green dashed circle
                cv2.putText(annotated, "Target", (center[0]-30, center[1]-40),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
            
            # Add frame number and detection count
            cv2.putText(annotated, f"Frame {self.frame_count}", (10, 30),
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
            cv2.putText(annotated, f"Bots: {len(microbots)}", (10, 70),
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
            
            # Save image
            output_path = self.output_folder / f"frame_{self.frame_count:04d}.png"
            cv2.imwrite(str(output_path), annotated)
        
        except Exception as e:
            self._log(f"Error saving annotated image: {e}")
    
    def _log(self, message):
        """Print log message if logging enabled."""
        if self.enable_logging:
            timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            print(f"[{timestamp}] {message}")
    
    def _save_log_entry(self, bot, stim_pixel):
        """Save detection to CSV file."""
        try:
            log_file = self.log_folder / "detection_log.csv"
            
            with open(log_file, 'a') as f:
                timestamp = datetime.now().isoformat()
                stim_x = stim_pixel[0] if stim_pixel else ""
                stim_y = stim_pixel[1] if stim_pixel else ""
                
                f.write(f"{timestamp},{self.frame_count},1,"
                       f"{bot.center.x},{bot.center.y},{bot.radius},"
                       f"{stim_x},{stim_y}\n")
        
        except Exception as e:
            self._log(f"Error saving log entry: {e}")
    
    def start(self):
        """Start the coordinator."""
        if self.running:
            return
        
        self.running = True
        self.frame_count = 0
        self.detection_count = 0
        
        self._log("Detection coordinator started (SAVE IMAGES MODE)")
        self._log(f"Annotated images will be saved to: {self.output_folder}")
    
    def stop(self):
        """Stop the coordinator."""
        if not self.running:
            return
        
        self.running = False
        
        self._log(f"Detection coordinator stopped")
        self._log(f"  Total frames: {self.frame_count}")
        self._log(f"  Bots detected: {self.detection_count} "
                 f"({100*self.detection_count/max(1,self.frame_count):.1f}%)")
        self._log(f"  Annotated images saved to: {self.output_folder}")
    
    def get_stats(self):
        """Get current statistics."""
        return {
            'frame_count': self.frame_count,
            'detection_count': self.detection_count,
            'detection_rate': self.detection_count / max(1, self.frame_count),
            'running': self.running,
            'last_detection': self.last_detection_time
        }


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description='Test live detection - saves annotated images'
    )
    
    parser.add_argument('--folder', required=True,
                       help='Folder to watch for new images')
    
    parser.add_argument('--output', default='detection_output',
                       help='Folder to save annotated images (default: detection_output)')
    
    parser.add_argument('--target', 
                       help='Target position as x,y (e.g., 512,512) - optional')
    
    parser.add_argument('--log-folder', default='detection_logs',
                       help='Where to save detection logs')
    
    parser.add_argument('--no-logging', action='store_true',
                       help='Disable console logging')
    
    # Detection parameters
    parser.add_argument('--method', default='contour',
                       choices=['contour', 'blob', 'hough'],
                       help='Detection method')
    
    parser.add_argument('--threshold', type=int, default=150,
                       help='Detection threshold (threshold_value)')
    
    parser.add_argument('--min-radius', type=int, default=30,
                       help='Minimum bot radius in pixels')
    
    parser.add_argument('--max-radius', type=int, default=60,
                       help='Maximum bot radius in pixels')
    
    return parser.parse_args()


def main():
    """Main entry point."""
    args = parse_args()
    
    # Parse target position (optional)
    target = None
    if args.target:
        try:
            target_x, target_y = map(float, args.target.split(','))
            target = Position(x=target_x, y=target_y)
        except:
            print(f"WARNING: Invalid target format '{args.target}'. Ignoring target.")
    
    print("=" * 70)
    print("autoTACSI v2 - Live Detection Test (SAVE IMAGES)")
    print("=" * 70)
    print(f"Watch folder: {args.folder}")
    print(f"Output folder: {args.output}")
    if target:
        print(f"Target (visualization only): ({target.x}, {target.y})")
    print(f"Detection: {args.method}, threshold={args.threshold}, "
          f"radius={args.min_radius}-{args.max_radius}px")
    print(f"Logging: {'Enabled' if not args.no_logging else 'Disabled'}")
    print("=" * 70)
    print("\nThis script saves annotated images - NO live viewer!")
    print("Check the output folder to see detection results.\n")
    print("=" * 70)
    
    # 1. Create detector
    detector = MicrobotDetector(
        method=args.method,
        threshold_value=args.threshold,
        min_radius=args.min_radius,
        max_radius=args.max_radius
    )
    
    # 2. Create controller (optional)
    controller = StimulationController() if target else None
    
    # 3. Create detection coordinator (SAVES IMAGES, NO VIEWER)
    coordinator = DetectionCoordinatorSaveImages(
        detector=detector,
        controller=controller,
        target=target,
        output_folder=args.output,
        enable_logging=not args.no_logging,
        log_folder=args.log_folder
    )
    
    # 4. Create file watcher
    watcher = FileWatcher(
        folder=args.folder,
        callback=coordinator.on_new_image,
        pattern="*.tif",
        skip_existing=True
    )
    
    # 5. Start everything
    print("\nStarting...")
    coordinator.start()
    watcher.start()
    
    print("\n✓ Detection system running!")
    print("Press Ctrl+C to stop\n")
    
    # 6. Run until interrupted
    try:
        while True:
            time.sleep(0.1)
    
    except KeyboardInterrupt:
        print("\n\nStopping...")
    
    finally:
        # 7. Clean shutdown
        watcher.stop()
        coordinator.stop()
        
        # Show final stats
        stats = coordinator.get_stats()
        print("\n" + "=" * 70)
        print("DETECTION TEST SUMMARY")
        print("=" * 70)
        print(f"Total frames processed: {stats['frame_count']}")
        print(f"Bots detected: {stats['detection_count']}")
        print(f"Detection rate: {stats['detection_rate']*100:.1f}%")
        print(f"Annotated images saved to: {args.output}")
        if args.log_folder:
            print(f"CSV log saved to: {args.log_folder}/detection_log.csv")
        print("=" * 70)


if __name__ == '__main__':
    main()