# autoTACSI/utils/image_io.py
"""Image loading and saving utilities."""
import cv2
import numpy as np
import tifffile
from pathlib import Path
from typing import Union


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
