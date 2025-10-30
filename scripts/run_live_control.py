#!/usr/bin/env python3
"""
Example: Complete live control loop with file watching and visualization.

This script demonstrates how to set up and run the complete autoTACSI system:
- File watcher monitors NIS output folder
- MasterCoordinator processes images and controls stimulation
- LiveDebugViewer shows real-time visualization (optional)

Usage:
    python run_live_control.py --folder /path/to/nis/output --target 500,500
    python run_live_control.py --folder /path/to/nis/output --target 500,500 --no-viewer
"""
import argparse
import time
from pathlib import Path

# NOTE: These imports assume autoTACSI is installed or PYTHONPATH is set
# If running from project root: export PYTHONPATH=/path/to/autoTACSI_v2
from autoTACSI.core import MicrobotDetector, StimulationController, Position
from autoTACSI.hardware import GalvoController
from autoTACSI.calibration import GalvoTransform
from autoTACSI.live import FileWatcher, MasterCoordinatorWithViewer


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(description='Run autoTACSI live control')
    
    parser.add_argument('--folder', required=True,
                       help='Folder to watch for new images')
    
    parser.add_argument('--target', required=True,
                       help='Target position as x,y (e.g., 500,500)')
    
    parser.add_argument('--calibration', default='configs/calibration.yaml',
                       help='Path to calibration file')
    
    parser.add_argument('--log-folder', default='logs',
                       help='Where to save logs')
    
    parser.add_argument('--no-viewer', action='store_true',
                       help='Disable live visualization')
    
    # Detection parameters
    parser.add_argument('--method', default='contour',
                       choices=['contour', 'blob', 'hough'],
                       help='Detection method')
    
    parser.add_argument('--threshold', type=int, default=150,
                       help='Detection threshold')
    
    parser.add_argument('--min-radius', type=int, default=30,
                       help='Minimum bot radius in pixels')
    
    parser.add_argument('--max-radius', type=int, default=60,
                       help='Maximum bot radius in pixels')
    
    # Galvo parameters
    parser.add_argument('--device', default='Dev1',
                       help='NI-DAQ device name')
    
    parser.add_argument('--stim-duration', type=int, default=100,
                       help='Stimulation duration in ms')
    
    return parser.parse_args()


def main():
    """Main entry point."""
    args = parse_args()
    
    # Parse target position
    try:
        target_x, target_y = map(float, args.target.split(','))
        target = Position(x=target_x, y=target_y)
    except:
        print(f"ERROR: Invalid target format '{args.target}'. Use: x,y (e.g., 500,500)")
        return
    
    print("=" * 60)
    print("autoTACSI v2 - Live Control System")
    print("=" * 60)
    print(f"Watch folder: {args.folder}")
    print(f"Target: ({target.x}, {target.y})")
    print(f"Detection: {args.method}, threshold={args.threshold}, "
          f"radius={args.min_radius}-{args.max_radius}px")
    print(f"Viewer: {'Enabled' if not args.no_viewer else 'Disabled'}")
    print("=" * 60)
    
    # 1. Create detector
    detector = MicrobotDetector(
        method=args.method,
        threshold_value=args.threshold,  # Note: using threshold_value to match detector.py
        min_radius=args.min_radius,
        max_radius=args.max_radius
    )
    
    # 2. Create controller
    controller = StimulationController()
    
    # 3. Create galvo interface
    galvo = GalvoController(device=args.device)
    
    # 4. Load calibration
    try:
        calibration = GalvoTransform.load(args.calibration)
    except:
        print(f"WARNING: Could not load calibration from {args.calibration}")
        print("Using default calibration (1:1 pixel to voltage)")
        calibration = GalvoTransform()  # Default
    
    # 5. Create master coordinator (with optional viewer)
    coordinator = MasterCoordinatorWithViewer(
        detector=detector,
        controller=controller,
        galvo=galvo,
        calibration=calibration,
        target=target,
        log_folder=args.log_folder,
        enable_logging=True,
        enable_viewer=not args.no_viewer
    )
    
    # 6. Create file watcher
    watcher = FileWatcher(
        folder=args.folder,
        callback=coordinator.on_new_image,
        pattern="*.tif",
        skip_existing=True
    )
    
    # 7. Start everything
    print("\nStarting...")
    coordinator.start()
    watcher.start()
    
    print("\n✓ System running!")
    print("Press Ctrl+C to stop\n")
    
    # 8. Run until interrupted
    try:
        while True:
            time.sleep(0.1)
    
    except KeyboardInterrupt:
        print("\n\nStopping...")
    
    finally:
        # 9. Clean shutdown
        watcher.stop()
        coordinator.stop()
        
        # Show stats
        stats = coordinator.get_stats()
        print(f"\nProcessed {stats['frame_count']} frames")
        print("Stopped cleanly")


if __name__ == '__main__':
    main()