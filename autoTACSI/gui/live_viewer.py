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
        QLabel, QCheckBox, QStatusBar, QGroupBox, QSlider,
        QComboBox, QFormLayout, QPushButton, QSpinBox, QDoubleSpinBox, QFrame
    )
    from PySide6.QtCore import Qt, Signal, QTimer
    from PySide6.QtGui import QImage, QPixmap, QPainter, QPen, QColor, QCursor
    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False
    # Define dummy classes for imports
    class QMainWindow: pass
    class Signal: pass


from autoTACSI.core import TrackedMicrobot, Position


class ClickableLabel(QLabel):
    """QLabel that emits a signal when clicked, passing image coordinates."""

    clicked = Signal(int, int)  # x, y in image coordinates

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap = None
        self._image_rect = None  # Actual rect where image is drawn

    def setPixmap(self, pixmap):
        """Override to track pixmap and calculate image rect."""
        self._pixmap = pixmap
        super().setPixmap(pixmap)

    def mousePressEvent(self, event):
        """Handle mouse press - convert to image coordinates."""
        if self._pixmap and not self._pixmap.isNull():
            # Get click position in widget coordinates
            click_x = event.pos().x()
            click_y = event.pos().y()

            # Calculate where the image is actually drawn (centered in label)
            label_width = self.width()
            label_height = self.height()
            pixmap_width = self._pixmap.width()
            pixmap_height = self._pixmap.height()

            # Calculate image position (centered)
            img_x = (label_width - pixmap_width) / 2.0
            img_y = (label_height - pixmap_height) / 2.0

            # Convert to image coordinates
            image_x = click_x - img_x
            image_y = click_y - img_y

            # Check if click is within image bounds
            if 0 <= image_x < pixmap_width and 0 <= image_y < pixmap_height:
                self.clicked.emit(int(image_x), int(image_y))

        super().mousePressEvent(event)


class LiveImageViewer(QMainWindow):
    """
    Real-time viewer for dual-channel microscopy with overlays.

    Displays:
    - Fluorescence image (left) - with optional overlays
    - Brightfield image (right)
    - Threshold image (optional, for tuning) - shows binary threshold
    """

    # Qt signal for thread-safe image updates
    # Args: fluor_img, bf_img, threshold_img, tracked_bots, target
    update_signal = Signal(np.ndarray, np.ndarray, object, list, object)

    # Qt signals for detection parameter changes (emitted when user adjusts sliders)
    # These are the viewer's OUTPUT - connect them to detector methods
    method_changed = Signal(str)  # Detection method ('blob', 'contour', 'hough')
    min_radius_changed = Signal(int)  # Minimum microbot radius (pixels)
    max_radius_changed = Signal(int)  # Maximum microbot radius (pixels)
    threshold_changed = Signal(object)  # Threshold value (float 0-255, or None for auto)
    circularity_changed = Signal(float)  # Circularity threshold (0.0-1.0)

    closed = Signal()  # Viewer window closed by the user

    # Qt signals for stimulation controls
    # These are the viewer's OUTPUT - connect them to coordinator methods
    start_stim_clicked = Signal()  # Start stimulation button clicked
    stop_stim_clicked = Signal()  # Stop stimulation button clicked
    stim_duration_changed = Signal(int)  # Duration in milliseconds
    stim_interval_changed = Signal(float)  # Interval in seconds
    stim_power_changed = Signal(float)  # Power as percentage (0-100)
    target_selected = Signal(float, float)  # Target position (x, y) in pixels

    def __init__(
        self,
        show_threshold: bool = False,
        show_parameters: bool = False,
        show_stimulation: bool = False,
        window_title: str = "autoTACSI Live Viewer",
        initial_method: str = 'contour',
        initial_min_radius: int = 15,
        initial_max_radius: int = 50,
        initial_threshold: float = 127,
        initial_circularity: float = 0.5,
        initial_stim_duration: int = 100,
        initial_stim_interval: float = 2.0,
        initial_stim_power: float = 2.0,
        initial_target: Optional[Tuple[float, float]] = None
    ):
        """
        Initialize live viewer.

        Args:
            show_threshold: If True, show threshold panel for parameter tuning
            show_parameters: If True, show parameter control panel with sliders
            show_stimulation: If True, show stimulation control panel
            window_title: Window title
            initial_method: Initial detection method
            initial_min_radius: Initial minimum radius
            initial_max_radius: Initial maximum radius
            initial_threshold: Initial threshold value
            initial_circularity: Initial circularity threshold
            initial_stim_duration: Initial stimulation duration in ms
            initial_stim_interval: Initial stimulation interval in seconds
            initial_stim_power: Initial laser power as percentage (0-100)
            initial_target: Initial target position (x, y), or None for center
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
        self.show_parameters = show_parameters
        self.show_stimulation = show_stimulation
        self.window_title = window_title

        # Initial detection parameter values
        self.initial_method = initial_method
        self.initial_min_radius = initial_min_radius
        self.initial_max_radius = initial_max_radius
        self.initial_threshold = initial_threshold
        self.initial_circularity = initial_circularity

        # Initial stimulation parameter values
        self.initial_stim_duration = initial_stim_duration
        self.initial_stim_interval = initial_stim_interval
        self.initial_stim_power = initial_stim_power
        self.initial_target = initial_target if initial_target else (512.0, 512.0)

        # State
        self.overlay_enabled = True
        self.frame_count = 0
        self.last_update_time = time.time()
        self.fps = 0.0
        self.target_selection_mode = False  # True when waiting for user to click target
        self.current_target = Position(*self.initial_target)  # Track current target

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

        # Larger window size with side panel layout
        self.resize(1600 if self.show_threshold else 1400, 900)

        # Central widget
        central = QWidget()
        self.setCentralWidget(central)

        # Main layout - horizontal split between images and controls
        main_layout = QHBoxLayout(central)
        main_layout.setSpacing(10)

        # Left side: Image panels
        images_container = QWidget()
        images_layout = QVBoxLayout(images_container)
        images_layout.setContentsMargins(0, 0, 0, 0)

        # Image display area
        image_panels_layout = QHBoxLayout()

        # Fluorescence panel (with overlays) - always clickable for target selection
        self.fluor_label = self._create_image_panel(
            "Fluorescence (with overlays)",
            clickable=True  # Always clickable
        )
        image_panels_layout.addWidget(self.fluor_label.parent())

        # Brightfield panel
        self.bf_label = self._create_image_panel("Brightfield")
        image_panels_layout.addWidget(self.bf_label.parent())

        # Optional threshold panel
        if self.show_threshold:
            self.threshold_label = self._create_image_panel("Threshold (tuning)")
            image_panels_layout.addWidget(self.threshold_label.parent())
        else:
            self.threshold_label = None

        images_layout.addLayout(image_panels_layout)
        main_layout.addWidget(images_container, stretch=1)  # Images get most space

        # Right side: Control panel
        control_panel = self._create_side_control_panel()
        main_layout.addWidget(control_panel)

        # Status bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Waiting for images...")

    def _create_side_control_panel(self) -> QWidget:
        """Create side control panel with dropdown for panel selection."""
        panel = QWidget()
        panel.setMaximumWidth(400)  # Limit width so images get more space
        layout = QVBoxLayout(panel)
        layout.setSpacing(15)

        # Title
        title = QLabel("Controls")
        title_font = title.font()
        title_font.setPointSize(14)
        title_font.setBold(True)
        title.setFont(title_font)
        layout.addWidget(title)

        # Panel selection dropdown
        panel_selector_layout = QFormLayout()
        self.panel_selector = QComboBox()
        self.panel_selector.addItem("Stimulation Controls")
        self.panel_selector.addItem("Detection Parameters")
        # Default to stimulation
        self.panel_selector.setCurrentIndex(0)
        self.panel_selector.currentIndexChanged.connect(self._on_panel_selection_changed)
        panel_selector_layout.addRow("Control Panel:", self.panel_selector)
        layout.addLayout(panel_selector_layout)

        # Separator
        separator = QFrame()
        separator.setFrameShape(QFrame.HLine)
        separator.setFrameShadow(QFrame.Sunken)
        layout.addWidget(separator)

        # View options
        view_options = QGroupBox("View Options")
        view_layout = QVBoxLayout()

        # Overlay checkbox
        self.overlay_checkbox = QCheckBox("Show Overlays")
        self.overlay_checkbox.setChecked(True)
        self.overlay_checkbox.stateChanged.connect(self._on_overlay_toggle)
        view_layout.addWidget(self.overlay_checkbox)

        # Threshold view checkbox (if enabled)
        if self.show_threshold:
            self.threshold_checkbox = QCheckBox("Show Threshold")
            self.threshold_checkbox.setChecked(True)
            self.threshold_checkbox.stateChanged.connect(self._on_threshold_toggle)
            view_layout.addWidget(self.threshold_checkbox)

        view_options.setLayout(view_layout)
        layout.addWidget(view_options)

        # Separator
        separator2 = QFrame()
        separator2.setFrameShape(QFrame.HLine)
        separator2.setFrameShadow(QFrame.Sunken)
        layout.addWidget(separator2)

        # Parameter control panel (always create, visibility controlled by dropdown)
        self.param_panel = self._create_parameter_panel()
        self.param_panel.setVisible(False)  # Initially hidden (stimulation is default)
        layout.addWidget(self.param_panel)

        # Stimulation control panel (always create, visibility controlled by dropdown)
        self.stim_panel = self._create_stimulation_panel()
        self.stim_panel.setVisible(True)  # Initially visible (default)
        layout.addWidget(self.stim_panel)

        # Stretch to push everything to top
        layout.addStretch()

        return panel

    def _create_image_panel(self, title: str, clickable: bool = False) -> QLabel:
        """
        Create an image display panel with title.

        Args:
            title: Panel title
            clickable: If True, use ClickableLabel for target selection

        Returns:
            QLabel or ClickableLabel instance
        """
        group = QGroupBox(title)
        layout = QVBoxLayout(group)

        # Use ClickableLabel for fluorescence panel if clickable requested
        if clickable:
            label = ClickableLabel()
            label.clicked.connect(self._on_image_clicked)
        else:
            label = QLabel()

        label.setAlignment(Qt.AlignCenter)
        label.setMinimumSize(400, 400)
        label.setStyleSheet("QLabel { background-color: black; }")
        label.setScaledContents(False)  # We'll handle scaling manually

        layout.addWidget(label)

        # Store group as parent for later access
        label._parent_group = group

        return label

    def _create_parameter_panel(self) -> QWidget:
        """Create parameter control panel with sliders."""
        panel = QGroupBox("Detection Parameters (Live Tuning)")
        layout = QFormLayout(panel)

        # Detection method selector
        self.method_combo = QComboBox()
        self.method_combo.addItems(['blob', 'contour', 'hough'])
        self.method_combo.setCurrentText(self.initial_method)
        self.method_combo.currentTextChanged.connect(self._on_method_changed)
        layout.addRow("Method:", self.method_combo)

        # Min radius slider
        min_radius_container = QWidget()
        min_radius_layout = QHBoxLayout(min_radius_container)
        min_radius_layout.setContentsMargins(0, 0, 0, 0)

        self.min_radius_slider = QSlider(Qt.Horizontal)
        self.min_radius_slider.setRange(1, 100)
        self.min_radius_slider.setValue(self.initial_min_radius)
        self.min_radius_slider.valueChanged.connect(self._on_min_radius_changed)

        self.min_radius_label = QLabel(f"{self.initial_min_radius} px")
        self.min_radius_label.setMinimumWidth(50)

        min_radius_layout.addWidget(self.min_radius_slider)
        min_radius_layout.addWidget(self.min_radius_label)
        layout.addRow("Min Radius:", min_radius_container)

        # Max radius slider
        max_radius_container = QWidget()
        max_radius_layout = QHBoxLayout(max_radius_container)
        max_radius_layout.setContentsMargins(0, 0, 0, 0)

        self.max_radius_slider = QSlider(Qt.Horizontal)
        self.max_radius_slider.setRange(1, 200)
        self.max_radius_slider.setValue(self.initial_max_radius)
        self.max_radius_slider.valueChanged.connect(self._on_max_radius_changed)

        self.max_radius_label = QLabel(f"{self.initial_max_radius} px")
        self.max_radius_label.setMinimumWidth(50)

        max_radius_layout.addWidget(self.max_radius_slider)
        max_radius_layout.addWidget(self.max_radius_label)
        layout.addRow("Max Radius:", max_radius_container)

        # Threshold slider (for contour method)
        threshold_container = QWidget()
        threshold_layout = QHBoxLayout(threshold_container)
        threshold_layout.setContentsMargins(0, 0, 0, 0)

        self.threshold_slider = QSlider(Qt.Horizontal)
        self.threshold_slider.setRange(0, 255)
        self.threshold_slider.setValue(int(self.initial_threshold))
        self.threshold_slider.valueChanged.connect(self._on_threshold_changed)

        self.threshold_value_label = QLabel(f"{int(self.initial_threshold)}")
        self.threshold_value_label.setMinimumWidth(50)

        threshold_layout.addWidget(self.threshold_slider)
        threshold_layout.addWidget(self.threshold_value_label)
        layout.addRow("Threshold:", threshold_container)

        # Auto threshold checkbox
        self.auto_threshold_checkbox = QCheckBox("Auto (Otsu)")
        self.auto_threshold_checkbox.setChecked(False)
        self.auto_threshold_checkbox.toggled.connect(self._on_auto_threshold_toggled)
        layout.addRow("", self.auto_threshold_checkbox)

        # Circularity slider (for contour method)
        circularity_container = QWidget()
        circularity_layout = QHBoxLayout(circularity_container)
        circularity_layout.setContentsMargins(0, 0, 0, 0)

        self.circularity_slider = QSlider(Qt.Horizontal)
        self.circularity_slider.setRange(0, 100)  # 0-100 maps to 0.0-1.0
        self.circularity_slider.setValue(int(self.initial_circularity * 100))
        self.circularity_slider.valueChanged.connect(self._on_circularity_changed)

        self.circularity_label = QLabel(f"{self.initial_circularity:.2f}")
        self.circularity_label.setMinimumWidth(50)

        circularity_layout.addWidget(self.circularity_slider)
        circularity_layout.addWidget(self.circularity_label)
        layout.addRow("Circularity:", circularity_container)

        return panel

    def _on_method_changed(self, method: str):
        """Handle detection method change."""
        self.method_changed.emit(method)

    def _on_min_radius_changed(self, value: int):
        """Handle min radius slider change."""
        self.min_radius_label.setText(f"{value} px")
        self.min_radius_changed.emit(value)

    def _on_max_radius_changed(self, value: int):
        """Handle max radius slider change."""
        self.max_radius_label.setText(f"{value} px")
        self.max_radius_changed.emit(value)

    def _on_threshold_changed(self, value: int):
        """Handle threshold slider change."""
        self.threshold_value_label.setText(f"{value}")
        # Only emit if auto threshold is not enabled
        if not self.auto_threshold_checkbox.isChecked():
            self.threshold_changed.emit(float(value))

    def _on_auto_threshold_toggled(self, checked: bool):
        """Handle auto threshold checkbox toggle."""
        if checked:
            # Disable slider and emit None for auto threshold
            self.threshold_slider.setEnabled(False)
            self.threshold_value_label.setText("Auto")
            self.threshold_changed.emit(None)
        else:
            # Enable slider and emit current slider value
            self.threshold_slider.setEnabled(True)
            value = self.threshold_slider.value()
            self.threshold_value_label.setText(f"{value}")
            self.threshold_changed.emit(float(value))

    def _on_circularity_changed(self, value: int):
        """Handle circularity slider change."""
        circularity = value / 100.0
        self.circularity_label.setText(f"{circularity:.2f}")
        self.circularity_changed.emit(circularity)

    def _create_stimulation_panel(self) -> QWidget:
        """Create stimulation control panel."""
        panel = QGroupBox("Stimulation Controls")
        layout = QVBoxLayout(panel)

        # Button row: Start/Stop
        button_layout = QHBoxLayout()
        self.start_stim_button = QPushButton("Start Stimulation")
        self.start_stim_button.clicked.connect(self._on_start_stim)
        button_layout.addWidget(self.start_stim_button)

        self.stop_stim_button = QPushButton("Stop Stimulation")
        self.stop_stim_button.clicked.connect(self._on_stop_stim)
        self.stop_stim_button.setEnabled(False)  # Initially disabled
        button_layout.addWidget(self.stop_stim_button)

        layout.addLayout(button_layout)

        # Parameters form
        form = QFormLayout()

        # Duration (ms)
        self.duration_spinbox = QSpinBox()
        self.duration_spinbox.setRange(1, 1000)
        self.duration_spinbox.setValue(self.initial_stim_duration)
        self.duration_spinbox.setSuffix(" ms")
        self.duration_spinbox.valueChanged.connect(self._on_duration_changed)
        form.addRow("Duration:", self.duration_spinbox)

        # Interval (s)
        self.interval_spinbox = QDoubleSpinBox()
        self.interval_spinbox.setRange(0.1, 10.0)
        self.interval_spinbox.setValue(self.initial_stim_interval)
        self.interval_spinbox.setSingleStep(0.1)
        self.interval_spinbox.setSuffix(" s")
        self.interval_spinbox.setDecimals(1)
        self.interval_spinbox.valueChanged.connect(self._on_interval_changed)
        form.addRow("Interval:", self.interval_spinbox)

        # Power (%)
        self.power_spinbox = QDoubleSpinBox()
        self.power_spinbox.setRange(0.0, 100.0)
        self.power_spinbox.setValue(self.initial_stim_power)
        self.power_spinbox.setSingleStep(0.5)
        self.power_spinbox.setSuffix(" %")
        self.power_spinbox.setDecimals(1)
        self.power_spinbox.valueChanged.connect(self._on_power_changed)
        form.addRow("Laser Power:", self.power_spinbox)

        # Mode (disabled for now)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(['single', 'sequential'])
        self.mode_combo.setEnabled(False)  # Greyed out as requested
        form.addRow("Mode:", self.mode_combo)

        layout.addLayout(form)

        # Target selection row
        target_layout = QHBoxLayout()
        self.target_label = QLabel(f"Target: ({self.initial_target[0]:.1f}, {self.initial_target[1]:.1f})")
        target_layout.addWidget(self.target_label)

        self.select_target_button = QPushButton("Select Target")
        self.select_target_button.clicked.connect(self._on_select_target)
        target_layout.addWidget(self.select_target_button)

        layout.addLayout(target_layout)

        return panel

    def _on_start_stim(self):
        """Handle start stimulation button click."""
        self.start_stim_button.setEnabled(False)
        self.stop_stim_button.setEnabled(True)
        self.start_stim_clicked.emit()

    def _on_stop_stim(self):
        """Handle stop stimulation button click."""
        self.start_stim_button.setEnabled(True)
        self.stop_stim_button.setEnabled(False)
        self.stop_stim_clicked.emit()

    def _on_duration_changed(self, value: int):
        """Handle duration spinbox change."""
        self.stim_duration_changed.emit(value)

    def _on_interval_changed(self, value: float):
        """Handle interval spinbox change."""
        self.stim_interval_changed.emit(value)

    def _on_power_changed(self, value: float):
        """Handle power spinbox change."""
        self.stim_power_changed.emit(value)

    def _on_select_target(self):
        """Handle select target button click - enter target selection mode."""
        self.target_selection_mode = True
        self.select_target_button.setText("Click on image...")
        self.select_target_button.setEnabled(False)
        # Change cursor on fluorescence image label
        if hasattr(self, 'fluor_label'):
            self.fluor_label.setCursor(QCursor(Qt.CrossCursor))

    def _on_image_clicked(self, x: int, y: int):
        """Handle click on fluorescence image - set target if in selection mode."""
        if self.target_selection_mode:
            # Exit selection mode
            self.target_selection_mode = False
            self.select_target_button.setText("Select Target")
            self.select_target_button.setEnabled(True)
            self.fluor_label.setCursor(QCursor(Qt.ArrowCursor))

            # Update target label
            self.target_label.setText(f"Target: ({float(x):.1f}, {float(y):.1f})")
            self.current_target = Position(float(x), float(y))

            # Emit signal for external handling
            self.target_selected.emit(float(x), float(y))

    def _on_overlay_toggle(self, state):
        """Handle overlay checkbox toggle."""
        self.overlay_enabled = (state == Qt.Checked)

    def _on_threshold_toggle(self, state):
        """Handle threshold checkbox toggle."""
        if self.threshold_label:
            self.threshold_label.parent().setVisible(state == Qt.Checked)

    def _on_panel_selection_changed(self, index):
        """Handle control panel selection change from dropdown."""
        if index == 0:  # Stimulation Controls
            self.stim_panel.setVisible(True)
            self.param_panel.setVisible(False)
        elif index == 1:  # Detection Parameters
            self.stim_panel.setVisible(False)
            self.param_panel.setVisible(True)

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
            print(f"[LiveViewer] Overlays enabled - drawing on frame {self.frame_count}")
            fluor_display = self._draw_overlays(fluor_display, tracked_bots, target)
        else:
            print(f"[LiveViewer] Overlays DISABLED on frame {self.frame_count}")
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

        # Ensure contiguous and uint8
        image_rgb = np.ascontiguousarray(image_rgb, dtype=np.uint8)

        # Convert to QImage for drawing
        height, width = image_rgb.shape[:2]
        bytes_per_line = 3 * width

        # Create QImage from bytes - this ensures proper data ownership
        q_image = QImage(
            image_rgb.tobytes(),
            width,
            height,
            bytes_per_line,
            QImage.Format_RGB888
        )

        # Create painter
        painter = QPainter(q_image)
        if not painter.isActive():
            print("[LiveViewer] ERROR: QPainter failed to initialize!")
            return image_rgb
        painter.setRenderHint(QPainter.Antialiasing)

        # Draw target (if present)
        if target:
            pen = QPen(QColor(0, 255, 0), 2)  # Green
            painter.setPen(pen)
            size = 20
            x, y = int(target.x), int(target.y)
            print(f"[LiveViewer] Drawing target at ({x}, {y})")
            # Draw crosshair
            painter.drawLine(x - size, y, x + size, y)
            painter.drawLine(x, y - size, x, y + size)
            # Draw circle
            painter.drawEllipse(x - size//2, y - size//2, size, size)

        # Draw tracked bots
        for bot in tracked_bots:
            x, y = int(bot.position.x), int(bot.position.y)
            radius = int(bot.radius)
            print(f"[LiveViewer] Drawing bot #{bot.id} at ({x}, {y}), radius={radius}")

            # Bot detection circle (cyan)
            pen = QPen(QColor(0, 255, 255), 2)
            painter.setPen(pen)
            painter.drawEllipse(x - radius, y - radius, 2 * radius, 2 * radius)

            # Bot ID text
            painter.drawText(x + radius + 5, y, f"#{bot.id}")

            # Stimulation point (if present)
            if bot.stimulation_point:
                stim_x, stim_y = int(bot.stimulation_point.x), int(bot.stimulation_point.y)
                print(f"[LiveViewer] Drawing stim point at ({stim_x}, {stim_y})")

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
        ptr = q_image.bits()
        if ptr is not None:
            arr = np.frombuffer(ptr, dtype=np.uint8).reshape(height, width, 3).copy()
            return arr
        else:
            # Fallback: return original image
            return image_rgb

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
        self.closed.emit()
