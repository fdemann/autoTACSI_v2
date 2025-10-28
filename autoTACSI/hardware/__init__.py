# autoTACSI/hardware/__init__.py
"""Hardware interfaces for microscope, galvo, and laser control."""

# Use the safe version with strict voltage enforcement by default
from .galvo_controller_safe import (
    GalvoController, 
    GalvoControllerSimulated,
    VoltageViolationError
)

# Calibration will be added next
# from .calibration import Calibration

__all__ = [
    'GalvoController',
    'GalvoControllerSimulated',
    'VoltageViolationError',
]