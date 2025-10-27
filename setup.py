# setup.py
"""Setup file for autoTACSI v2 - Live microscopy control system"""

from setuptools import setup, find_packages

setup(
    name="autoTACSI",
    version="2.0.0",
    description="Automated Thermally Actuated Cell Sorting and Isolation - Live Control System",
    author="Your Name",
    packages=find_packages(),
    install_requires=[
        'numpy>=1.20.0',
        'opencv-python>=4.5.0',
        'matplotlib>=3.3.0',
        'tifffile>=2021.0.0',
        'scikit-image>=0.18.0',
        'pyyaml>=5.4.0',
        'watchdog>=2.1.0',  # For file watching
    ],
    extras_require={
        'hardware': [
            'pymmcore-plus>=0.6.0',  # Micro-Manager interface
            'nidaqmx>=0.6.0',  # For NI-DAQ (galvo control)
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
            'autotacsi-test=scripts.test_detection:main',
            'autotacsi-live=scripts.run_live_control:main',
        ],
    },
)
