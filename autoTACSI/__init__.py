# autoTACSI/__init__.py
"""
autoTACSI v0.2
A platform for automating thermally activated cell-signal imaging microbots
Friedrich Demann, MicroRobotic Bioengineering Lab, 2025
"""

__version__ = "0.2.0"
__author__ = "Friedrich Demann, MicroRobotic Bioengineering Lab"

from .core import Position, Microbot, MicrobotDetector, StimulationController
from .visualization import Visualizer
from .utils import load_image, save_image

__all__ = [
    'Position',
    'Microbot',
    'MicrobotDetector',
    'StimulationController',
    'Visualizer',
    'load_image',
    'save_image',
]
