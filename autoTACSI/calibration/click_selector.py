import matplotlib.pyplot as plt
import numpy as np
from pathlib import Path

try:
    import tifffile
    TIFFFILE_AVAILABLE = True
except ImportError:
    TIFFFILE_AVAILABLE = False
    from PIL import Image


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
        if TIFFFILE_AVAILABLE:
            image = tifffile.imread(str(image_path))
        else:
            image = np.array(Image.open(image_path))

        # Handle multi-channel or 3D images (take first channel/plane)
        if image.ndim > 2:
            image = image[0] if image.shape[0] < image.shape[-1] else image[:, :, 0]

        # 2-3. Create matplotlib figure and display
        fig, ax = plt.subplots(figsize=(10, 8))
        ax.imshow(image, cmap='gray', aspect='equal', interpolation='none')

        # 4. Add title
        ax.set_title("Click on the laser spot", fontsize=14, fontweight='bold')
        ax.set_xlabel('X (pixels)')
        ax.set_ylabel('Y (pixels)')

        # 5. Get click from user
        print("  Waiting for click... (click on the laser spot in the displayed image)")
        plt.show(block=False)
        clicks = plt.ginput(1, timeout=0)  # No timeout, wait indefinitely

        # 6. Extract coordinates
        if not clicks:
            # User closed window without clicking
            plt.close(fig)
            return None

        x, y = clicks[0]

        # 7. Close figure
        plt.close(fig)

        # 8. Return coordinates as tuple
        return (x, y)
