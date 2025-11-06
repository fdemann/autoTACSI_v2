import numpy as np
from pathlib import Path
from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton, QApplication
from PySide6.QtCore import Qt, QPoint, Signal, QThread, QObject, QMutex, QWaitCondition
from PySide6.QtGui import QPixmap, QImage, QPainter, QPen, QColor
from autoTACSI.utils.image_io import load_image


class ClickableImageLabel(QLabel):
    """QLabel that emits a signal when clicked with image coordinates."""

    clicked = Signal(float, float)  # Emits (x, y) in image coordinates

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setAlignment(Qt.AlignCenter)
        self._image_size = None
        self._click_position = None

    def set_image_size(self, width, height):
        """Store the original image size for coordinate conversion."""
        self._image_size = (width, height)

    def mousePressEvent(self, event):
        """Handle mouse press and emit click coordinates in image space."""
        if event.button() == Qt.LeftButton and self._image_size is not None:
            # Convert widget coordinates to image coordinates
            widget_pos = event.pos()
            image_coords = self._widget_to_image_coords(widget_pos)

            if image_coords is not None:
                self._click_position = image_coords
                self.clicked.emit(image_coords[0], image_coords[1])
                self.update()  # Trigger repaint to show click marker

    def _widget_to_image_coords(self, widget_pos):
        """Convert widget position to image coordinates."""
        if self._image_size is None or self.pixmap() is None:
            return None

        # Get the pixmap and its display rect
        pixmap = self.pixmap()
        label_rect = self.rect()

        # Calculate the rect where the pixmap is actually drawn (centered with scaling)
        pixmap_ratio = pixmap.width() / pixmap.height()
        label_ratio = label_rect.width() / label_rect.height()

        if pixmap_ratio > label_ratio:
            # Pixmap is wider - fit to width
            display_width = label_rect.width()
            display_height = display_width / pixmap_ratio
        else:
            # Pixmap is taller - fit to height
            display_height = label_rect.height()
            display_width = display_height * pixmap_ratio

        # Calculate offset (centered)
        x_offset = (label_rect.width() - display_width) / 2
        y_offset = (label_rect.height() - display_height) / 2

        # Check if click is within the image bounds
        click_x = widget_pos.x() - x_offset
        click_y = widget_pos.y() - y_offset

        if click_x < 0 or click_x > display_width or click_y < 0 or click_y > display_height:
            return None

        # Convert to image coordinates
        img_width, img_height = self._image_size
        image_x = (click_x / display_width) * img_width
        image_y = (click_y / display_height) * img_height

        return (image_x, image_y)

    def paintEvent(self, event):
        """Override paint to draw click marker if present."""
        super().paintEvent(event)

        # Draw a crosshair at the click position
        if self._click_position is not None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)

            # Convert image coords back to widget coords for drawing
            widget_pos = self._image_to_widget_coords(self._click_position)
            if widget_pos is not None:
                # Draw green crosshair
                pen = QPen(QColor(0, 255, 0), 2)
                painter.setPen(pen)

                x, y = widget_pos
                size = 15

                # Horizontal line
                painter.drawLine(int(x - size), int(y), int(x + size), int(y))
                # Vertical line
                painter.drawLine(int(x), int(y - size), int(x), int(y + size))

                # Draw circle
                painter.drawEllipse(QPoint(int(x), int(y)), 8, 8)

    def _image_to_widget_coords(self, image_pos):
        """Convert image coordinates to widget coordinates for drawing."""
        if self._image_size is None or self.pixmap() is None:
            return None

        # Same logic as _widget_to_image_coords but reversed
        pixmap = self.pixmap()
        label_rect = self.rect()

        pixmap_ratio = pixmap.width() / pixmap.height()
        label_ratio = label_rect.width() / label_rect.height()

        if pixmap_ratio > label_ratio:
            display_width = label_rect.width()
            display_height = display_width / pixmap_ratio
        else:
            display_height = label_rect.height()
            display_width = display_height * pixmap_ratio

        x_offset = (label_rect.width() - display_width) / 2
        y_offset = (label_rect.height() - display_height) / 2

        img_width, img_height = self._image_size
        widget_x = (image_pos[0] / img_width) * display_width + x_offset
        widget_y = (image_pos[1] / img_height) * display_height + y_offset

        return (widget_x, widget_y)


class ClickSelectorDialog(QDialog):
    """Dialog for selecting a point on an image."""

    def __init__(self, image, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Click on the Laser Spot")
        self.setModal(True)

        # Get screen geometry to size dialog appropriately
        app = QApplication.instance()
        if app:
            screen = app.primaryScreen()
            screen_geometry = screen.availableGeometry()
            # Use 90% of screen width and height for dialog
            dialog_width = int(screen_geometry.width() * 0.9)
            dialog_height = int(screen_geometry.height() * 0.9)
            self.resize(dialog_width, dialog_height)
        else:
            self.resize(1800, 1200)  # Fallback size

        self._selected_position = None

        # Create layout
        layout = QVBoxLayout()

        # Instruction label
        instruction = QLabel("Click on the laser spot in the image")
        instruction.setAlignment(Qt.AlignCenter)
        instruction.setStyleSheet("font-size: 14pt; font-weight: bold; padding: 10px;")
        layout.addWidget(instruction)

        # Image label
        self.image_label = ClickableImageLabel()
        self.image_label.clicked.connect(self._on_image_clicked)
        self.image_label.setScaledContents(False)  # We'll handle scaling manually
        layout.addWidget(self.image_label, stretch=1)

        # Convert numpy array to QPixmap and scale to fit dialog
        qimage = self._numpy_to_qimage(image)
        self.original_pixmap = QPixmap.fromImage(qimage)

        # Scale pixmap to fit in dialog while maintaining aspect ratio
        # Leave room for instruction label, status label, and buttons (~200px vertically, ~50px horizontally)
        max_width = self.width() - 50
        max_height = self.height() - 200
        scaled_pixmap = self.original_pixmap.scaled(
            max_width, max_height,
            Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.image_label.setPixmap(scaled_pixmap)
        self.image_label.set_image_size(image.shape[1], image.shape[0])

        # Status label
        self.status_label = QLabel("No point selected")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("font-size: 11pt; padding: 5px;")
        layout.addWidget(self.status_label)

        # Buttons
        self.accept_button = QPushButton("Accept")
        self.accept_button.setEnabled(False)
        self.accept_button.clicked.connect(self.accept)
        self.accept_button.setStyleSheet("font-size: 11pt; padding: 8px;")
        self.accept_button.setDefault(True)  # Make this the default button (activated by Enter)

        cancel_button = QPushButton("Cancel")
        cancel_button.clicked.connect(self.reject)
        cancel_button.setStyleSheet("font-size: 11pt; padding: 8px;")

        button_layout = QVBoxLayout()
        button_layout.addWidget(self.accept_button)
        button_layout.addWidget(cancel_button)
        layout.addLayout(button_layout)

        self.setLayout(layout)

    def _numpy_to_qimage(self, image):
        """Convert numpy array to QImage."""
        # Ensure image is 2D
        if image.ndim > 2:
            image = image[0] if image.shape[0] < image.shape[-1] else image[:, :, 0]

        # Normalize to 8-bit
        if image.dtype != np.uint8:
            image = ((image - image.min()) / (image.max() - image.min()) * 255).astype(np.uint8)

        # Ensure array is contiguous in memory (required for QImage)
        if not image.flags['C_CONTIGUOUS']:
            image = np.ascontiguousarray(image)

        height, width = image.shape
        bytes_per_line = width

        # Create QImage and copy the data to prevent numpy array from being garbage collected
        # Using .copy() ensures the QImage owns its data and isn't dependent on the numpy array
        qimage = QImage(image.data, width, height, bytes_per_line, QImage.Format_Grayscale8)
        return qimage.copy()

    def _on_image_clicked(self, x, y):
        """Handle image click."""
        self._selected_position = (x, y)
        self.status_label.setText(f"Selected: ({x:.1f}, {y:.1f})")
        self.accept_button.setEnabled(True)

    def get_position(self):
        """Return the selected position or None if cancelled."""
        return self._selected_position

    def keyPressEvent(self, event):
        """Handle keyboard events - accept on Enter/Return if point is selected."""
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            # Only accept if a point has been selected
            if self._selected_position is not None and self.accept_button.isEnabled():
                self.accept()
                return
        # Pass other events to parent
        super().keyPressEvent(event)


class DialogInvoker(QObject):
    """Helper class to invoke dialogs on the main thread via signals."""

    # Signal to request showing a dialog on the main thread
    show_dialog_requested = Signal(object)  # Emits the image array

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result = None
        self.mutex = QMutex()
        self.wait_condition = QWaitCondition()

        # Connect signal to slot - this ensures the slot runs on the object's thread (main thread)
        self.show_dialog_requested.connect(self._show_dialog_slot, Qt.BlockingQueuedConnection)

    def _show_dialog_slot(self, image):
        """Slot that runs on the main thread to show the dialog."""
        dialog = ClickSelectorDialog(image)
        dialog_result = dialog.exec()

        if dialog_result == QDialog.Accepted:
            self.result = dialog.get_position()
        else:
            self.result = None


class ClickSelector:
    """Display image and get user click coordinates using PySide6."""

    def __init__(self):
        # Ensure QApplication exists
        self.app = QApplication.instance()
        if self.app is None:
            self.app = QApplication([])

        # Create dialog invoker that lives on the main thread
        self.dialog_invoker = DialogInvoker()
        # Move to main thread if not already there
        self.dialog_invoker.moveToThread(self.app.thread())

    def get_click_position(self, image_path):
        """
        Display image and wait for user to click on laser spot.

        This method is thread-safe and will ensure the dialog is created on the main thread,
        even if called from a background thread (required for macOS compatibility).

        Args:
            image_path: Path to TIFF image

        Returns:
            tuple: (pixel_x, pixel_y) coordinates of click or None if cancelled
        """
        # Load image using centralized loader
        image = load_image(image_path)

        # Handle multi-channel or 3D images (take first channel/plane)
        if image.ndim > 2:
            image = image[0] if image.shape[0] < image.shape[-1] else image[:, :, 0]

        # Create and show dialog
        print("  Waiting for click... (click on the laser spot in the displayed image)")

        # Check if we're on the main thread
        if QThread.currentThread() == self.app.thread():
            # We're on the main thread - execute directly
            return self._show_dialog_directly(image)
        else:
            # We're on a background thread - use signal to invoke on main thread
            # Reset result
            self.dialog_invoker.result = None

            # Emit signal - this will block until the slot completes due to BlockingQueuedConnection
            self.dialog_invoker.show_dialog_requested.emit(image)

            return self.dialog_invoker.result

    def _show_dialog_directly(self, image):
        """
        Internal method that creates and shows the dialog directly.
        Must be called on the main thread.

        Args:
            image: Numpy array of the image

        Returns:
            tuple: (pixel_x, pixel_y) coordinates of click or None if cancelled
        """
        dialog = ClickSelectorDialog(image)
        result = dialog.exec()

        if result == QDialog.Accepted:
            position = dialog.get_position()
            return position
        else:
            # User cancelled
            return None
