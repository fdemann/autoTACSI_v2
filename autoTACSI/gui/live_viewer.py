"""
LiveImageViewer - Real-time PySide6 viewer for dual-channel microscopy.

Features:
- Side-by-side fluorescence and brightfield display
- Optional threshold view (for parameter tuning)
- Overlay of detections and stimulation points (fluorescence only)
- Thread-safe updates via Qt signals
- Real-time FPS calculation
- Status bar with frame count and detection info
"""
import numpy as np
import time
from typing import List, Optional, Tuple
from pathlib import Path

try:
    from PySide6.QtWidgets import (
        QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
        QLabel, QCheckBox, QStatusBar, QGroupBox
    )
    from PySide6.QtCore import Qt, Signal, QTimer
    from PySide6.QtGui import QImage, QPixmap, QPainter, QPen, QColor
    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False
    # Define dummy classes for imports
    class QMainWindow: pass
    class Signal: pass


from autoTACSI.core import TrackedMicrobot, Position


class LiveImageViewer(QMainWindow):
    """
    Real-time viewer for dual-channel microscopy with overlays.

    Displays:
    - Fluorescence image (left) - with optional overlays
    - Brightfield image (right)
    - Threshold image (optional, for tuning) - shows binary threshold
    """

    # Qt signal for thread-safe updates
    # Args: fluor_img, bf_img, threshold_img, tracked_bots, target
    update_signal = Signal(np.ndarray, np.ndarray, object, list, object)

    def __init__(
        self,
        show_threshold: bool = False,
        window_title: str = "autoTACSI Live Viewer"
    ):
        """
        Initialize live viewer.

        Args:
            show_threshold: If True, show threshold panel for parameter tuning
            window_title: Window title
        """
        if not PYSIDE6_AVAILABLE:
            raise ImportError(
                "PySide6 is not installed. Install with:\n"
                "  conda install PySide6\n"
                "  or pip install PySide6"
            )

        super().__init__()

        # Settings
        self.show_threshold = show_threshold
        self.window_title = window_title

        # State
        self.overlay_enabled = True
        self.frame_count = 0
        self.last_update_time = time.time()
        self.fps = 0.0

        # Setup UI
        self._setup_ui()

        # Connect signal to slot (thread-safe updates)
        self.update_signal.connect(self._update_display)

        # FPS update timer
        self.fps_timer = QTimer()
        self.fps_timer.timeout.connect(self._update_status_bar)
        self.fps_timer.start(1000)  # Update every second

    def _setup_ui(self):
        """Setup user interface."""
        self.setWindowTitle(self.window_title)
        self.resize(1600 if self.show_threshold else 1200, 600)

        # Central widget
        central = QWidget()
        self.setCentralWidget(central)

        # Main layout
        main_layout = QVBoxLayout(central)

        # Top controls
        controls = self._create_controls()
        main_layout.addWidget(controls)

        # Image panels
        images_layout = QHBoxLayout()

        # Fluorescence panel (with overlays)
        self.fluor_label = self._create_image_panel("Fluorescence (with overlays)")
        images_layout.addWidget(self.fluor_label.parent())

        # Brightfield panel
        self.bf_label = self._create_image_panel("Brightfield")
        images_layout.addWidget(self.bf_label.parent())

        # Optional threshold panel
        if self.show_threshold:
            self.threshold_label = self._create_image_panel("Threshold (tuning)")
            images_layout.addWidget(self.threshold_label.parent())
        else:
            self.threshold_label = None

        main_layout.addLayout(images_layout)

        # Status bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Waiting for images...")

    def _create_controls(self) -> QWidget:
        """Create control panel."""
        controls = QWidget()
        layout = QHBoxLayout(controls)

        # Overlay checkbox
        self.overlay_checkbox = QCheckBox("Show Overlays")
        self.overlay_checkbox.setChecked(True)
        self.overlay_checkbox.stateChanged.connect(self._on_overlay_toggle)
        layout.addWidget(self.overlay_checkbox)

        # Threshold view checkbox (if enabled)
        if self.show_threshold:
            self.threshold_checkbox = QCheckBox("Show Threshold")
            self.threshold_checkbox.setChecked(True)
            self.threshold_checkbox.stateChanged.connect(self._on_threshold_toggle)
            layout.addWidget(self.threshold_checkbox)

        layout.addStretch()
        return controls

    def _create_image_panel(self, title: str) -> QLabel:
        """Create an image display panel with title."""
        group = QGroupBox(title)
        layout = QVBoxLayout(group)

        label = QLabel()
        label.setAlignment(Qt.AlignCenter)
        label.setMinimumSize(400, 400)
        label.setStyleSheet("QLabel { background-color: black; }")
        label.setScaledContents(False)  # We'll handle scaling manually

        layout.addWidget(label)

        # Store group as parent for later access
        label._parent_group = group

        return label

    def _on_overlay_toggle(self, state):
        """Handle overlay checkbox toggle."""
        self.overlay_enabled = (state == Qt.Checked)

    def _on_threshold_toggle(self, state):
        """Handle threshold checkbox toggle."""
        if self.threshold_label:
            self.threshold_label.parent().setVisible(state == Qt.Checked)

    # ==================== Public API ====================

    def update(
        self,
        fluor_img: np.ndarray,
        bf_img: np.ndarray,
        threshold_img: Optional[np.ndarray],
        tracked_bots: List[TrackedMicrobot],
        target: Optional[Position]
    ):
        """
        Update viewer with new images and detection results.

        This method is thread-safe and can be called from any thread.

        Args:
            fluor_img: Fluorescence image (8-bit numpy array)
            bf_img: Brightfield image (8-bit numpy array)
            threshold_img: Threshold image (binary, optional)
            tracked_bots: List of detected microbots
            target: Target position (optional)
        """
        # Emit signal for thread-safe UI update
        self.update_signal.emit(fluor_img, bf_img, threshold_img, tracked_bots, target)

    # ==================== Internal (Qt Main Thread Only) ====================

    def _update_display(
        self,
        fluor_img: np.ndarray,
        bf_img: np.ndarray,
        threshold_img: Optional[np.ndarray],
        tracked_bots: List[TrackedMicrobot],
        target: Optional[Position]
    ):
        """
        Update display (runs in Qt main thread via signal).

        Args:
            fluor_img: Fluorescence image
            bf_img: Brightfield image
            threshold_img: Threshold image (optional)
            tracked_bots: List of tracked microbots
            target: Target position
        """
        self.frame_count += 1

        # Calculate FPS
        current_time = time.time()
        elapsed = current_time - self.last_update_time
        if elapsed > 0:
            self.fps = 1.0 / elapsed
        self.last_update_time = current_time

        # Update fluorescence panel (with overlays)
        fluor_display = fluor_img.copy()
        if self.overlay_enabled:
            fluor_display = self._draw_overlays(fluor_display, tracked_bots, target)
        self._update_image_panel(self.fluor_label, fluor_display)

        # Update brightfield panel (no overlays)
        self._update_image_panel(self.bf_label, bf_img)

        # Update threshold panel (if enabled)
        if self.threshold_label and threshold_img is not None:
            self._update_image_panel(self.threshold_label, threshold_img)

    def _draw_overlays(
        self,
        image: np.ndarray,
        tracked_bots: List[TrackedMicrobot],
        target: Optional[Position]
    ) -> np.ndarray:
        """
        Draw detection and stimulation overlays on image.

        Args:
            image: Image to draw on (8-bit grayscale)
            tracked_bots: List of tracked microbots
            target: Target position

        Returns:
            Image with overlays (RGB)
        """
        # Convert to RGB for colored overlays
        if len(image.shape) == 2:
            image_rgb = np.stack([image, image, image], axis=-1)
        else:
            image_rgb = image.copy()

        # Convert to QImage for drawing
        height, width = image_rgb.shape[:2]
        bytes_per_line = 3 * width
        q_image = QImage(
            image_rgb.data,
            width,
            height,
            bytes_per_line,
            QImage.Format_RGB888
        )

        # Create painter
        painter = QPainter(q_image)
        painter.setRenderHint(QPainter.Antialiasing)

        # Draw target (if present)
        if target:
            pen = QPen(QColor(0, 255, 0), 2)  # Green
            painter.setPen(pen)
            size = 20
            x, y = int(target.x), int(target.y)
            # Draw crosshair
            painter.drawLine(x - size, y, x + size, y)
            painter.drawLine(x, y - size, x, y + size)
            # Draw circle
            painter.drawEllipse(x - size//2, y - size//2, size, size)

        # Draw tracked bots
        for bot in tracked_bots:
            x, y = int(bot.position.x), int(bot.position.y)
            radius = int(bot.radius)

            # Bot detection circle (cyan)
            pen = QPen(QColor(0, 255, 255), 2)
            painter.setPen(pen)
            painter.drawEllipse(x - radius, y - radius, 2 * radius, 2 * radius)

            # Bot ID text
            painter.drawText(x + radius + 5, y, f"#{bot.id}")

            # Stimulation point (if present)
            if bot.stimulation_point:
                stim_x, stim_y = int(bot.stimulation_point[0]), int(bot.stimulation_point[1])

                # Draw line from bot to stim point (yellow)
                pen = QPen(QColor(255, 255, 0), 1, Qt.DashLine)
                painter.setPen(pen)
                painter.drawLine(x, y, stim_x, stim_y)

                # Stimulation point marker (red)
                pen = QPen(QColor(255, 0, 0), 2)
                painter.setPen(pen)
                marker_size = 10
                painter.drawEllipse(
                    stim_x - marker_size//2,
                    stim_y - marker_size//2,
                    marker_size,
                    marker_size
                )

                # Draw crosshair on stim point
                painter.drawLine(stim_x - marker_size, stim_y, stim_x + marker_size, stim_y)
                painter.drawLine(stim_x, stim_y - marker_size, stim_x, stim_y + marker_size)

        painter.end()

        # Convert back to numpy
        ptr = q_image.constBits()
        arr = np.array(ptr).reshape(height, width, 3)
        return arr

    def _update_image_panel(self, label: QLabel, image: np.ndarray):
        """
        Update image panel with new image.

        Args:
            label: QLabel to update
            image: Image to display (grayscale or RGB)
        """
        if image is None:
            return

        # Ensure 8-bit
        if image.dtype != np.uint8:
            image = (image * 255).astype(np.uint8)

        # Convert to QImage
        height, width = image.shape[:2]

        if len(image.shape) == 2:
            # Grayscale
            bytes_per_line = width
            q_image = QImage(
                image.data,
                width,
                height,
                bytes_per_line,
                QImage.Format_Grayscale8
            )
        else:
            # RGB
            bytes_per_line = 3 * width
            q_image = QImage(
                image.data,
                width,
                height,
                bytes_per_line,
                QImage.Format_RGB888
            )

        # Scale to fit label while preserving aspect ratio
        pixmap = QPixmap.fromImage(q_image)
        scaled_pixmap = pixmap.scaled(
            label.size(),
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation
        )

        label.setPixmap(scaled_pixmap)

    def _update_status_bar(self):
        """Update status bar (called by timer)."""
        msg = f"Frame: {self.frame_count} | FPS: {self.fps:.1f}"
        self.status_bar.showMessage(msg)

    def closeEvent(self, event):
        """Handle window close event."""
        self.fps_timer.stop()
        event.accept()
