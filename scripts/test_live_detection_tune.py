#!/usr/bin/env python3
"""
Live Detection with Interactive Tuning - FIXED VERSION

Workflow:
1. Script starts and waits for first image
2. Opens interactive viewer to tune detection parameters
3. User adjusts parameters until detection works well
4. User types 'continue' to start live processing
5. Processes all subsequent images with tuned parameters

Usage:
    python test_live_detection_tune.py --folder C:\Data\input --output C:\Data\output --target 512,512
"""
import argparse
import time
from pathlib import Path
from datetime import datetime
import numpy as np
from PIL import Image
import cv2
import matplotlib
matplotlib.use('TkAgg')  # Set backend before importing pyplot
import matplotlib.pyplot as plt
from matplotlib.patches import Circle
import threading

from autoTACSI.core import MicrobotDetector, StimulationController, Position
from autoTACSI.live import FileWatcher
from autoTACSI.utils.image_io import load_image_with_cleanup


class InteractiveTuningCoordinator:
    """Coordinator with interactive parameter tuning on first image."""
    
    def __init__(self, initial_params, controller=None, target=None,
                 output_folder=None, log_folder=None, delete_images_after_use=True):
        """
        Initialize coordinator with interactive tuning.

        Args:
            initial_params: Dict with method, threshold, min_radius, max_radius
            controller: StimulationController (optional)
            target: Target position (optional)
            output_folder: Where to save annotated images
            log_folder: Where to save CSV log
            delete_images_after_use: If True, delete images after loading (default: True)
        """
        self.params = initial_params.copy()
        self.controller = controller
        self.target = target
        self.output_folder = Path(output_folder) if output_folder else Path("detection_output")
        self.log_folder = Path(log_folder) if log_folder else None
        self.delete_images_after_use = delete_images_after_use

        # State
        self.tuning_complete = False  # Changed from tuning_mode
        self.running = False
        self.frame_count = 0
        self.detection_count = 0

        # For handling first image in main thread
        self.first_image_path = None
        self.first_image_ready = threading.Event()

        # Detector (will be recreated after tuning)
        self.detector = None
        self._create_detector()

        # Create folders
        self.output_folder.mkdir(parents=True, exist_ok=True)
        if self.log_folder:
            self.log_folder.mkdir(parents=True, exist_ok=True)
            self._create_log_file()
    
    def _create_detector(self):
        """Create detector with current parameters."""
        self.detector = MicrobotDetector(
            method=self.params['method'],
            threshold_value=self.params['threshold'],
            min_radius=self.params['min_radius'],
            max_radius=self.params['max_radius']
        )
    
    def _create_log_file(self):
        """Create CSV log file with header."""
        if not self.log_folder:
            return
        log_file = self.log_folder / "detection_log.csv"
        if not log_file.exists():
            with open(log_file, 'w') as f:
                f.write("timestamp,frame,num_bots,bot_x,bot_y,bot_radius,stim_x,stim_y\n")
    
    def on_new_image(self, image_path):
        """Called when file watcher detects new image (runs in background thread)."""
        if not self.running:
            return
        
        # If tuning not complete, save path for main thread to handle
        if not self.tuning_complete:
            if self.first_image_path is None:  # Only save the very first image
                self.first_image_path = image_path
                self.first_image_ready.set()
            return  # Don't process until tuning is done
        
        # Normal processing mode (tuning already complete)
        self._process_image(image_path)
    
    def _process_image(self, image_path):
        """Process a single image (called after tuning is complete)."""
        # Load image
        image = self._load_and_delete_image(image_path)
        if image is None:
            return
        
        self.frame_count += 1
        start_time = time.time()
        
        try:
            # Detect bots
            microbots = self.detector.detect(image)
            
            # Calculate stimulation point if bot found
            stim_pixel = None
            if microbots:
                self.detection_count += 1
                bot = microbots[0]
                bot_pos = (bot.position.x, bot.position.y)

                if self.controller and self.target:
                    stim_pixel = self.controller.calculate_stimulation_point(bot, self.target)
                
                elapsed = (time.time() - start_time) * 1000
                self._log(
                    f"Frame {self.frame_count}: Detected bot at ({bot_pos[0]:.0f},{bot_pos[1]:.0f}), "
                    f"radius={bot.radius:.1f}px"
                    + (f" → Would stim at ({stim_pixel.x:.0f},{stim_pixel.y:.0f})" if stim_pixel else "")
                    + f" [{elapsed:.1f}ms]"
                )
                
                if self.log_folder:
                    self._save_log_entry(bot, stim_pixel)
            else:
                elapsed = (time.time() - start_time) * 1000
                self._log(f"Frame {self.frame_count}: No bots detected [{elapsed:.1f}ms]")
            
            # Save annotated image
            self._save_annotated_image(image, microbots, stim_pixel)
        
        except Exception as e:
            self._log(f"Frame {self.frame_count}: ERROR - {e}")
            import traceback
            traceback.print_exc()
    
    def wait_and_tune(self, file_watcher):
        """Wait for first image and run interactive tuning (runs in main thread)."""
        self._log("Waiting for first image to start tuning...")
        
        # Wait for first image
        if not self.first_image_ready.wait(timeout=300):  # 5 minute timeout
            self._log("ERROR: Timeout waiting for first image")
            return False
        
        # Load the first image
        self._log("First image received - starting interactive tuning...")
        first_image = self._load_image_no_delete(self.first_image_path)
        
        if first_image is None:
            self._log("ERROR: Could not load first image")
            return False
        
        # Run interactive tuning (in main thread - matplotlib is happy!)
        self._interactive_tuning(first_image, Path(self.first_image_path).name)
        
        # Recreate detector with final parameters
        self._create_detector()
        self.tuning_complete = True
        
        self._log(f"Tuning complete! Final parameters:")
        self._log(f"  Method: {self.params['method']}")
        self._log(f"  Threshold: {self.params['threshold']}")
        self._log(f"  Min radius: {self.params['min_radius']}px")
        self._log(f"  Max radius: {self.params['max_radius']}px")
        
        # Verify detector has correct parameters
        self._log(f"Detector verification:")
        self._log(f"  detector.method = {self.detector.method}")
        self._log(f"  detector.threshold_value = {self.detector.threshold_value}")
        self._log(f"  detector.min_radius = {self.detector.min_radius}")
        self._log(f"  detector.max_radius = {self.detector.max_radius}")
        
        # Test detection on first image to confirm parameters work
        test_detections = self.detector.detect(first_image)
        self._log(f"Test detection on first image: {len(test_detections)} bot(s) found")
        if test_detections:
            for i, bot in enumerate(test_detections, 1):
                self._log(f"  Bot {i}: center=({bot.center.x:.1f}, {bot.center.y:.1f}), radius={bot.radius:.1f}px")
        
        # CRITICAL: Clear the FileWatcher's seen files so it will process new images
        self._log("Resetting file tracking...")
        file_watcher._seen_files.clear()
        
        self._log("\nNow processing all subsequent images...")
        
        # Now delete the first image
        try:
            import os
            os.remove(self.first_image_path)
        except:
            pass
        
        return True
    
    def _interactive_tuning(self, image, image_name):
        """Interactive parameter tuning on first image (runs in main thread)."""
        print("\n" + "="*70)
        print("INTERACTIVE TUNING MODE")
        print("="*70)
        print("Adjust parameters until detection works well, then type 'continue'")
        print("="*70)
        
        # Show initial detection with default parameters
        print(f"\nTesting with initial parameters...")
        print(f"[DEBUG] Image shape: {image.shape}, dtype: {image.dtype}, "
              f"min: {image.min()}, max: {image.max()}")
        initial_detections = self.detector.detect(image)
        print(f"Initial detection: {len(initial_detections)} bot(s) found")
        if initial_detections:
            for i, bot in enumerate(initial_detections, 1):
                print(f"  Bot {i}: position=({bot.position.x:.1f}, {bot.position.y:.1f}), radius={bot.radius:.1f}px")
        
        while True:
            # Detect with current parameters
            print(f"[DEBUG] About to detect with: method={self.detector.method}, "
                  f"threshold={self.detector.threshold_value}, "
                  f"min_radius={self.detector.min_radius}, max_radius={self.detector.max_radius}")
            microbots = self.detector.detect(image)
            print(f"[DEBUG] Detection result: {len(microbots)} bot(s)")
            
            # Show results
            self._show_tuning_view(image, image_name, microbots)
            
            # Print current state
            print("\n" + "-"*70)
            print(f"Detected: {len(microbots)} bot(s)")
            print(f"Current parameters:")
            print(f"  method={self.params['method']}, threshold={self.params['threshold']}, "
                  f"min_radius={self.params['min_radius']}, max_radius={self.params['max_radius']}")
            print("\nCommands:")
            print("  m <method>        - Set method (contour/blob/hough)")
            print("  t <value|auto>    - Set threshold (number or 'auto')")
            print("  min <value>       - Set min_radius")
            print("  max <value>       - Set max_radius")
            print("  r                 - Refresh with current parameters")
            print("  continue          - Accept parameters and start live processing")
            print("-"*70)
            
            cmd = input("\n> ").strip().lower()
            
            if cmd == 'continue':
                plt.close('all')
                break
            elif cmd == 'r':
                continue
            elif cmd.startswith('m '):
                method = cmd.split()[1]
                if method in ['contour', 'blob', 'hough']:
                    self.params['method'] = method
                    self._create_detector()
                    print(f"✓ Method set to: {method}")
                else:
                    print("✗ Invalid method! Use: contour, blob, or hough")
            elif cmd.startswith('t '):
                val = cmd.split()[1]
                if val == 'auto':
                    self.params['threshold'] = None
                    print("✓ Threshold set to: auto")
                else:
                    try:
                        self.params['threshold'] = int(val)
                        print(f"✓ Threshold set to: {self.params['threshold']}")
                    except:
                        print("✗ Invalid threshold! Use a number or 'auto'")
                self._create_detector()
            elif cmd.startswith('min '):
                try:
                    self.params['min_radius'] = int(cmd.split()[1])
                    self._create_detector()
                    print(f"✓ Min radius set to: {self.params['min_radius']}px")
                except:
                    print("✗ Invalid value!")
            elif cmd.startswith('max '):
                try:
                    self.params['max_radius'] = int(cmd.split()[1])
                    self._create_detector()
                    print(f"✓ Max radius set to: {self.params['max_radius']}px")
                except:
                    print("✗ Invalid value!")
            else:
                print("✗ Unknown command!")
    
    def _show_tuning_view(self, image, image_name, microbots):
        """Show detection results with matplotlib."""
        plt.close('all')
        
        # Convert to 8-bit for display
        if image.dtype == np.uint16:
            # Normalize 16-bit range to 8-bit by rescaling
            img_min = image.min()
            img_max = image.max()
            if img_max > img_min:
                display = ((image - img_min) / (img_max - img_min) * 255).astype(np.uint8)
            else:
                display = np.zeros_like(image, dtype=np.uint8)
        else:
            display = image.copy()
        
        # Create figure with 3 subplots
        fig, axes = plt.subplots(1, 3, figsize=(18, 6))
        
        # 1. Original image
        axes[0].imshow(display, cmap='gray')
        axes[0].set_title(f'Original Image\n{image_name}', fontsize=12)
        axes[0].axis('off')
        
        # 2. Binary threshold (if contour method)
        if self.params['method'] == 'contour':
            gray8 = display  # Already converted to uint8 above
            print(f"[DEBUG] gray8 before threshold: min={gray8.min()}, max={gray8.max()}, dtype={gray8.dtype}")
            if self.params['threshold'] is not None:
                _, binary = cv2.threshold(gray8, self.params['threshold'], 255, cv2.THRESH_BINARY)
            else:
                _, binary = cv2.threshold(gray8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            print(f"[DEBUG] binary after threshold: min={binary.min()}, max={binary.max()}, unique values={np.unique(binary)}")
            axes[1].imshow(binary, cmap='gray', vmin=0, vmax=255)
            axes[1].set_title('Binary Threshold', fontsize=12)
        else:
            axes[1].imshow(display, cmap='gray')
            axes[1].set_title('Preprocessing', fontsize=12)
        axes[1].axis('off')
        
        # 3. Detection results
        if len(display.shape) == 2:
            result = cv2.cvtColor(display, cv2.COLOR_GRAY2BGR)
        else:
            result = display.copy()
        
        for bot in microbots:
            center = (int(bot.position.x), int(bot.position.y))
            radius = int(bot.radius)
            cv2.circle(result, center, radius, (0, 255, 0), 2)
            cv2.circle(result, center, 3, (0, 255, 0), -1)
        
        # Add target if specified
        if self.target:
            target_center = (int(self.target.x), int(self.target.y))
            cv2.circle(result, target_center, 30, (255, 0, 0), 2)
        
        axes[2].imshow(result)
        axes[2].set_title(f'Detected: {len(microbots)} bot(s)', fontsize=12, 
                         color='green' if len(microbots) > 0 else 'red')
        axes[2].axis('off')
        
        plt.tight_layout()
        plt.show(block=False)
        plt.pause(0.1)
    
    def _load_image_no_delete(self, image_path):
        """Load image without deleting (for tuning)."""
        return load_image_with_cleanup(image_path, delete_after=False)
    
    def _load_and_delete_image(self, image_path):
        """Load image and optionally delete the file."""
        return load_image_with_cleanup(image_path, delete_after=self.delete_images_after_use)
    
    def _save_annotated_image(self, image, microbots, stim_pixel):
        """Save image with annotations to output folder."""
        try:
            # Convert to 8-bit and color
            if image.dtype == np.uint16:
                # Normalize 16-bit range to 8-bit by rescaling
                img_min = image.min()
                img_max = image.max()
                if img_max > img_min:
                    gray8 = ((image - img_min) / (img_max - img_min) * 255).astype(np.uint8)
                else:
                    gray8 = np.zeros_like(image, dtype=np.uint8)
            else:
                gray8 = image if image.dtype == np.uint8 else image.astype(np.uint8)
            
            if len(gray8.shape) == 2:
                annotated = cv2.cvtColor(gray8, cv2.COLOR_GRAY2BGR)
            else:
                annotated = gray8.copy()
            
            # Draw bots (blue circles)
            for bot in microbots:
                center = (int(bot.position.x), int(bot.position.y))
                radius = int(bot.radius)
                cv2.circle(annotated, center, radius, (255, 0, 0), 2)
                cv2.putText(annotated, "Bot", (center[0]-20, center[1]-radius-10),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 0), 2)
            
            # Draw stimulation point (red cross)
            if stim_pixel:
                x, y = int(stim_pixel.x), int(stim_pixel.y)
                size = 20
                cv2.line(annotated, (x-size, y), (x+size, y), (0, 0, 255), 3)
                cv2.line(annotated, (x, y-size), (x, y+size), (0, 0, 255), 3)
                cv2.putText(annotated, "Stim", (x+10, y-10),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2)
            
            # Draw target (green circle)
            if self.target:
                center = (int(self.target.x), int(self.target.y))
                cv2.circle(annotated, center, 30, (0, 255, 0), 2)
                cv2.putText(annotated, "Target", (center[0]-30, center[1]-40),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
            
            # Add info
            cv2.putText(annotated, f"Frame {self.frame_count}", (10, 30),
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
            cv2.putText(annotated, f"Bots: {len(microbots)}", (10, 70),
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
            
            # Save
            output_path = self.output_folder / f"frame_{self.frame_count:04d}.png"
            cv2.imwrite(str(output_path), annotated)
        
        except Exception as e:
            self._log(f"Error saving annotated image: {e}")
    
    def _log(self, message):
        """Print log message."""
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        print(f"[{timestamp}] {message}")
    
    def _save_log_entry(self, bot, stim_pixel):
        """Save detection to CSV file."""
        try:
            log_file = self.log_folder / "detection_log.csv"
            with open(log_file, 'a') as f:
                timestamp = datetime.now().isoformat()
                stim_x = stim_pixel.x if stim_pixel else ""
                stim_y = stim_pixel.y if stim_pixel else ""
                f.write(f"{timestamp},{self.frame_count},1,"
                       f"{bot.position.x},{bot.position.y},{bot.radius},{stim_x},{stim_y}\n")
        except Exception as e:
            self._log(f"Error saving log entry: {e}")
    
    def start(self):
        """Start the coordinator."""
        self.running = True
        self._log("Interactive tuning coordinator started")
    
    def stop(self):
        """Stop the coordinator."""
        self.running = False
        plt.close('all')
        self._log(f"Coordinator stopped")
        if self.tuning_complete:  # Only show stats if we processed frames
            self._log(f"  Total frames: {self.frame_count}")
            self._log(f"  Bots detected: {self.detection_count} "
                     f"({100*self.detection_count/max(1,self.frame_count):.1f}%)")
            self._log(f"  Annotated images saved to: {self.output_folder}")


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description='Live detection with interactive tuning'
    )
    
    parser.add_argument('--folder', required=True,
                       help='Folder to watch for new images')
    
    parser.add_argument('--output', default='detection_output',
                       help='Folder to save annotated images')
    
    parser.add_argument('--target',
                       help='Target position as x,y (e.g., 512,512)')
    
    parser.add_argument('--log-folder', default='detection_logs',
                       help='Where to save detection logs')
    
    # Initial parameters (can be tuned interactively)
    parser.add_argument('--method', default='contour',
                       choices=['contour', 'blob', 'hough'],
                       help='Initial detection method')
    
    parser.add_argument('--threshold', type=int, default=150,
                       help='Initial threshold')
    
    parser.add_argument('--min-radius', type=int, default=30,
                       help='Initial min radius')
    
    parser.add_argument('--max-radius', type=int, default=60,
                       help='Initial max radius')
    
    return parser.parse_args()


def main():
    """Main entry point."""
    args = parse_args()
    
    # Parse target
    target = None
    if args.target:
        try:
            target_x, target_y = map(float, args.target.split(','))
            target = Position(x=target_x, y=target_y)
        except:
            print(f"WARNING: Invalid target format. Ignoring.")
    
    print("=" * 70)
    print("autoTACSI v0.2 - Live Detection with Interactive Tuning")
    print("=" * 70)
    print(f"Watch folder: {args.folder}")
    print(f"Output folder: {args.output}")
    if target:
        print(f"Target: ({target.x}, {target.y})")
    print(f"Initial parameters: method={args.method}, threshold={args.threshold}, "
          f"radius={args.min_radius}-{args.max_radius}px")
    print("=" * 70)
    print("\nWorkflow:")
    print("1. Script will wait for first image")
    print("2. Interactive tuning window will open")
    print("3. Adjust parameters until detection works")
    print("4. Type 'continue' to start live processing")
    print("=" * 70)
    
    # Initial parameters
    params = {
        'method': args.method,
        'threshold': args.threshold,
        'min_radius': args.min_radius,
        'max_radius': args.max_radius
    }
    
    # Create controller (optional)
    controller = StimulationController() if target else None
    
    # Create coordinator
    coordinator = InteractiveTuningCoordinator(
        initial_params=params,
        controller=controller,
        target=target,
        output_folder=args.output,
        log_folder=args.log_folder
    )
    
    # Create file watcher
    watcher = FileWatcher(
        folder=args.folder,
        callback=coordinator.on_new_image,
        pattern="*.tif",
        skip_existing=True,
        recursive=True
    )
    
    # Start
    print("\nStarting...")
    coordinator.start()
    watcher.start()
    
    print("\n✓ System running - waiting for first image...")
    print("(Acquire an image in NIS to start tuning)\n")
    
    # Wait for first image and run tuning in main thread
    if not coordinator.wait_and_tune(watcher):
        print("Failed to complete tuning")
        watcher.stop()
        return
    
    # Run until interrupted
    try:
        print("\n✓ Live processing active - Press Ctrl+C to stop\n")
        while True:
            time.sleep(0.1)
    except KeyboardInterrupt:
        print("\n\nStopping...")
    finally:
        watcher.stop()
        coordinator.stop()


if __name__ == '__main__':
    main()