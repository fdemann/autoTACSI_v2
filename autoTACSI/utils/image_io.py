# autoTACSI/utils/image_io.py
"""Image loading and saving utilities."""
import cv2
import numpy as np
import tifffile
import os
from pathlib import Path
from typing import Union, Optional


def load_image(filepath: Union[str, Path]) -> np.ndarray:
    """Load image from file (supports TIFF, PNG, JPG)."""
    filepath = Path(filepath)
    
    if filepath.suffix.lower() in ['.tif', '.tiff']:
        return tifffile.imread(str(filepath))
    else:
        return cv2.imread(str(filepath))


def save_image(image: np.ndarray,
               filepath: Union[str, Path],
               normalize: bool = False):
    """Save image to file."""
    filepath = Path(filepath)

    if normalize and image.dtype != np.uint8:
        image = ((image - image.min()) / (image.max() - image.min()) * 255).astype(np.uint8)

    if filepath.suffix.lower() in ['.tif', '.tiff']:
        tifffile.imwrite(str(filepath), image)
    else:
        cv2.imwrite(str(filepath), image)


def load_image_with_cleanup(filepath: Union[str, Path],
                            delete_after: bool = True) -> Optional[np.ndarray]:
    """
    Load image from file and optionally delete it after loading.

    This is the recommended function for production workflows where images
    should be processed and removed to prevent disk space issues. For debugging,
    set delete_after=False to preserve images.

    Args:
        filepath: Path to image file (supports TIFF, PNG, JPG)
        delete_after: If True, delete file after loading (default: True)
                     Set to False for debugging to preserve images

    Returns:
        Image as numpy array, or None if loading failed

    Example:
        # Production: delete after loading
        image = load_image_with_cleanup(path, delete_after=True)

        # Debugging: keep images
        image = load_image_with_cleanup(path, delete_after=False)
    """
    filepath = Path(filepath)

    try:
        # Load the image
        image = load_image(filepath)

        # Delete file if requested
        if delete_after:
            try:
                os.remove(filepath)
            except Exception as e:
                print(f"Warning: Could not delete {filepath.name}: {e}")

        return image

    except Exception as e:
        print(f"Error loading image {filepath.name}: {e}")

        # Try to delete anyway if requested (cleanup partial/corrupt files)
        if delete_after:
            try:
                if filepath.exists():
                    os.remove(filepath)
                    print(f"  Deleted corrupt/unreadable file: {filepath.name}")
            except Exception as del_error:
                print(f"  Could not delete corrupt file: {del_error}")

        return None
