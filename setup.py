# setup.py
"""Setup file for autoTACSI v0.2 - Live microscopy control system"""

from setuptools import setup, find_packages

setup(
    name="autoTACSI",
    version="0.2.0",
    description="A platform for automating thermally activated cell-signal imaging microbots",
    author="Friedrich Demann, MicroRobotic Bioengineering Lab",
    packages=find_packages(),
    install_requires=[
        'numpy>=1.20.0',
        'opencv-python>=4.5.0',
        'matplotlib>=3.3.0',
        'tifffile>=2021.0.0',
        'pillow>=8.0.0',  # For image loading
        'watchdog>=2.1.0',  # For file watching
        'nidaqmx>=0.6.0',  # For NI-DAQ (galvo/laser control)
        'PySide6>=6.0.0',  # For GUI (startup window and live viewer)
    ],
    extras_require={
        'micromanager': [
            'pymmcore-plus>=0.6.0',  # Micro-Manager interface (optional)
        ],
        'dev': [
            'pytest>=6.2.0',
            'black>=21.0',
            'flake8>=3.9.0',
        ],
    },
    python_requires='>=3.8',
    entry_points={
        'console_scripts': [
            'autotacsi=scripts.run_autotacsi:main',
            'autotacsi-viewer=scripts.run_live_viewer:main',
            'autotacsi-calibrate=scripts.calibrate_galvo:main',
            'autotacsi-tune=scripts.test_live_detection_tune:main',
        ],
    },
)