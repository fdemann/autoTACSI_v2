#!/usr/bin/env python
"""
Test detection on static images - Interactive parameter tuning
"""
import sys
import cv2
import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path

from autoTACSI.core import MicrobotDetector, Position
from autoTACSI.utils import load_image


def test_detection(image_path: str,
                   method: str = 'contour',
                   min_radius: int = 10,
                   max_radius: int = 100,
                   threshold: int = None,
                   show_preprocessing: bool = True):
    """Test detection with adjustable parameters."""
    print(f"\n{'='*60}")
    print(f"Testing Detection: {Path(image_path).name}")
    print(f"{'='*60}")
    print(f"Method: {method}, Radius: {min_radius}-{max_radius}px, Threshold: {threshold or 'Auto'}")
    
    # Load and convert image
    image = load_image(image_path)
    print(f"Loaded: {image.shape}, dtype: {image.dtype}")
    
    if len(image.shape) == 3:
        gray = np.mean(image, axis=2).astype(image.dtype)
    else:
        gray = image.copy()
    
    # Convert to 8-bit
    if gray.dtype == np.uint16:
        gray8 = cv2.normalize(gray.astype(np.float32), None, 0, 255, 
                             cv2.NORM_MINMAX).astype(np.uint8)
        print(f"Converted 16-bit to 8-bit: [{gray.min()}-{gray.max()}] → [0-255]")
    else:
        gray8 = gray.astype(np.uint8)
    
    print(f"Mean intensity: {gray8.mean():.1f}, Std: {gray8.std():.1f}")
    
    # Detect
    detector = MicrobotDetector(
        method=method,
        min_radius=min_radius,
        max_radius=max_radius,
        threshold_value=threshold
    )
    
    print(f"\nDetecting...")
    microbots = detector.detect(gray8)
    print(f"Found: {len(microbots)} microbot(s)")
    
    for i, bot in enumerate(microbots):
        print(f"\n  Bot {i+1}:")
        print(f"    Center: ({bot.center.x:.1f}, {bot.center.y:.1f})")
        print(f"    Radius: {bot.radius:.1f}px")
        print(f"    Confidence: {bot.confidence:.3f}")
    
    # Visualize
    visualize(gray8, microbots, method, show_preprocessing, detector)
    return microbots


def visualize(gray8, microbots, method, show_preprocessing, detector):
    """Show detection results."""
    n_plots = 3 if show_preprocessing else 2
    fig, axes = plt.subplots(1, n_plots, figsize=(6*n_plots, 6))
    
    if n_plots == 2:
        axes = [None, axes[0], axes[1]]
    
    # Preprocessing view
    if show_preprocessing:
        if method == 'contour':
            if detector.threshold_value is not None:
                _, binary = cv2.threshold(gray8, detector.threshold_value, 255, cv2.THRESH_BINARY)
            else:
                _, binary = cv2.threshold(gray8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            axes[0].imshow(binary, cmap='gray')
            axes[0].set_title('Binary Threshold')
        elif method == 'blob':
            display = gray8.copy() if np.mean(gray8) <= 127 else 255 - gray8
            axes[0].imshow(display, cmap='gray')
            axes[0].set_title('Preprocessed')
        elif method == 'hough':
            blurred = cv2.GaussianBlur(gray8, (9, 9), 2)
            axes[0].imshow(blurred, cmap='gray')
            axes[0].set_title('Gaussian Blur')
        axes[0].axis('off')
    
    # Original
    ax_idx = 1 if show_preprocessing else 0
    axes[ax_idx].imshow(gray8, cmap='gray')
    axes[ax_idx].set_title('Original Image')
    axes[ax_idx].axis('off')
    
    # Detection results
    ax_idx = 2 if show_preprocessing else 1
    result = cv2.cvtColor(gray8, cv2.COLOR_GRAY2BGR)
    for bot in microbots:
        center = (int(bot.center.x), int(bot.center.y))
        radius = int(bot.radius)
        cv2.circle(result, center, radius, (0, 255, 0), 2)
        cv2.circle(result, center, 3, (0, 255, 0), -1)
        cv2.line(result, center, (center[0] + radius, center[1]), (0, 255, 0), 1)
    
    axes[ax_idx].imshow(result)
    axes[ax_idx].set_title(f'Detected: {len(microbots)} bot(s)')
    axes[ax_idx].axis('off')
    
    plt.tight_layout()
    plt.show()


def interactive_tuning(image_path: str):
    """Interactive parameter adjustment."""
    print("\n" + "="*60)
    print("INTERACTIVE DETECTION TUNING")
    print("="*60)
    
    params = {'method': 'contour', 'min_radius': 10, 'max_radius': 100, 'threshold': None}
    
    while True:
        test_detection(image_path, **params, show_preprocessing=True)
        
        print("\n" + "-"*60)
        print(f"Current: method={params['method']}, min={params['min_radius']}, "
              f"max={params['max_radius']}, threshold={params['threshold']}")
        print("\nCommands: m [method], min [val], max [val], t [val|auto], r, q")
        
        cmd = input("\n> ").strip().lower()
        
        if cmd == 'q':
            break
        elif cmd == 'r':
            continue
        elif cmd.startswith('m '):
            new = cmd.split()[1]
            if new in ['blob', 'contour', 'hough']:
                params['method'] = new
        elif cmd.startswith('min '):
            try:
                params['min_radius'] = int(cmd.split()[1])
            except:
                print("Invalid value!")
        elif cmd.startswith('max '):
            try:
                params['max_radius'] = int(cmd.split()[1])
            except:
                print("Invalid value!")
        elif cmd.startswith('t '):
            val = cmd.split()[1]
            params['threshold'] = None if val == 'auto' else int(val)


def main():
    """Main entry point."""
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python test_detection.py <image.tif>")
        print("  python test_detection.py <image.tif> --interactive")
        sys.exit(1)
    
    image_path = sys.argv[1]
    
    if '--interactive' in sys.argv:
        interactive_tuning(image_path)
    else:
        test_detection(image_path, method='contour', min_radius=10, max_radius=100)


if __name__ == '__main__':
    main()
