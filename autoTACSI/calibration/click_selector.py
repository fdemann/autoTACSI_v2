import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path

try:
    import tifffile
    HAS_TIFFFILE = True
except ImportError:
    from PIL import Image
    HAS_TIFFFILE = False


class ClickSelector:
    """Display image and get user click coordinates."""

    def __init__(self):
        pass

    def get_click_position(self, image_path):
        """
        Display image and wait for user to click on laser spot.

        Args:
            image_path: Path to TIFF image

        Returns:
            tuple: (pixel_x, pixel_y) coordinates of click or None if cancelled
        """
        # 1. Load image
        image_path = Path(image_path)
        if not image_path.exists():
            print(f"ERROR: Image not found: {image_path}")
            return None

        if HAS_TIFFFILE:
            image = tifffile.imread(str(image_path))
        else:
            image = np.array(Image.open(image_path))

        # Handle multi-channel images (take first channel)
        if image.ndim > 2:
            image = image[..., 0] if image.shape[-1] < image.shape[0] else image[0]

        # 2-3. Create figure and display
        fig, ax = plt.subplots(figsize=(10, 8))
        ax.imshow(image, cmap='gray', aspect='equal', interpolation='none')

        # 4. Add title and instructions
        ax.set_title("Click on the laser spot", fontsize=14, fontweight='bold')
        ax.set_xlabel("X (pixels)")
        ax.set_ylabel("Y (pixels)")

        # Add crosshair on hover
        def on_move(event):
            if event.inaxes:
                ax.axhline(event.ydata, color='red', linewidth=0.5, alpha=0.5)
                ax.axvline(event.xdata, color='red', linewidth=0.5, alpha=0.5)
                fig.canvas.draw_idle()

        fig.canvas.mpl_connect('motion_notify_event', on_move)

        # 5. Get click position
        print("  (Close window or press ESC to cancel)")
        plt.tight_layout()

        try:
            clicks = plt.ginput(1, timeout=0)  # Wait indefinitely for one click
        except Exception as e:
            print(f"  ERROR: Failed to get click: {e}")
            plt.close(fig)
            return None

        # 7. Close figure
        plt.close(fig)

        # 6, 8. Extract and return coordinates
        if not clicks:
            print("  No click received (cancelled)")
            return None

        x, y = clicks[0]
        return (float(x), float(y))