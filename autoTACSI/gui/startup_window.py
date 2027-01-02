"""
Startup Window for autoTACSI

This window serves as the entrance menu for the application,
allowing users to configure folders, detect hardware, calibrate,
and launch the main detection viewer.
"""

from pathlib import Path
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QPushButton, QFileDialog, QGroupBox, QMessageBox, QLineEdit,
    QProgressDialog
)
from PySide6.QtCore import Qt, Signal, QThread
from PySide6.QtGui import QFont


class CalibrationWorker(QThread):
    """Worker thread for running calibration without blocking the GUI."""

    # Signals to communicate with the main thread
    finished = Signal(object)  # Emits the transform object when successful
    error = Signal(str)  # Emits error message if calibration fails
    status_update = Signal(str)  # Emits status updates during calibration

    def __init__(self, galvo, watch_folder, parent=None):
        """
        Initialize calibration worker.

        Args:
            galvo: GalvoController instance
            watch_folder: Path to watch folder for images
            parent: Parent QObject
        """
        super().__init__(parent)
        self.galvo = galvo
        self.watch_folder = watch_folder
        self._coordinator = None
        self._cancelled = False

    def cancel(self):
        """Turn the laser off and end calibration."""
        self._cancelled = True
        if self._coordinator is not None:
            self._coordinator.cancel()

    def run(self):
        """Run calibration in background thread."""
        from autoTACSI.calibration import CalibrationCoordinator

        try:
            self.status_update.emit("Creating calibration coordinator...")

            # Create calibration coordinator
            coordinator = CalibrationCoordinator(
                galvo=self.galvo,
                watch_folder=str(self.watch_folder),
                laser_power=0.02,  # 2% power
                delete_images_after_use=False,
                interactive_prompt=False  # Skip terminal prompt - already confirmed
            )
            self._coordinator = coordinator
            if self._cancelled:
                coordinator.cancel()

            self.status_update.emit("Running calibration... (see console and dialog windows)")

            # Run calibration (this will block this thread, not the GUI thread)
            transform = coordinator.run_calibration()

            if transform:
                self.finished.emit(transform)
            else:
                self.error.emit("Calibration was cancelled or failed")

        except Exception as e:
            self.error.emit(str(e))


class StartupWindow(QMainWindow):
    """Main startup window for autoTACSI configuration and launch."""

    # Signal emitted when user wants to start detection
    start_detection = Signal(dict)  # Emits configuration dict

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("autoTACSI v0.2 - Startup")
        self.resize(800, 600)

        # Configuration state
        self.watch_folder = None
        self.output_folder = None
        self.calibration_file = None
        self.hardware_detected = False
        self.hardware_device = None

        # Setup UI
        self._setup_ui()

        # Check for hardware on startup
        self._detect_hardware()

    def _setup_ui(self):
        """Setup the user interface."""
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        main_layout = QVBoxLayout()
        main_layout.setSpacing(20)
        main_layout.setContentsMargins(20, 20, 20, 20)

        # Title
        title = QLabel("autoTACSI v0.2")
        title_font = QFont()
        title_font.setPointSize(24)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(title)

        subtitle = QLabel("A platform for automating thermally activated cell-signal imaging microbots")
        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setStyleSheet("font-size: 11pt; color: #666;")
        main_layout.addWidget(subtitle)

        affiliation = QLabel("MicroRobotic Bioengineering Lab, 2025")
        affiliation.setAlignment(Qt.AlignCenter)
        affiliation.setStyleSheet("font-size: 9pt; color: #888; margin-bottom: 20px;")
        main_layout.addWidget(affiliation)

        # Configuration Section
        config_group = self._create_configuration_section()
        main_layout.addWidget(config_group)

        # Hardware Status Section
        hardware_group = self._create_hardware_section()
        main_layout.addWidget(hardware_group)

        # Calibration Section
        calibration_group = self._create_calibration_section()
        main_layout.addWidget(calibration_group)

        # Action Buttons
        action_layout = self._create_action_buttons()
        main_layout.addLayout(action_layout)

        # Status bar
        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet(
            "background-color: #f0f0f0; padding: 8px; border-radius: 4px;"
        )
        main_layout.addWidget(self.status_label)

        central_widget.setLayout(main_layout)

    def _create_configuration_section(self):
        """Create the folder configuration section."""
        group = QGroupBox("Folder Configuration")
        group.setStyleSheet("QGroupBox { font-weight: bold; }")

        layout = QGridLayout()
        layout.setSpacing(10)

        # Watch folder
        layout.addWidget(QLabel("Watch Folder:"), 0, 0)
        self.watch_folder_label = QLabel("Not selected")
        self.watch_folder_label.setStyleSheet(
            "background-color: white; padding: 5px; border: 1px solid #ccc; border-radius: 3px;"
        )
        layout.addWidget(self.watch_folder_label, 0, 1)

        watch_folder_btn = QPushButton("Browse...")
        watch_folder_btn.clicked.connect(self._select_watch_folder)
        layout.addWidget(watch_folder_btn, 0, 2)

        # Output folder
        layout.addWidget(QLabel("Output Folder:"), 1, 0)
        self.output_folder_label = QLabel("Same as watch folder")
        self.output_folder_label.setStyleSheet(
            "background-color: white; padding: 5px; border: 1px solid #ccc; border-radius: 3px;"
        )
        layout.addWidget(self.output_folder_label, 1, 1)

        output_folder_btn = QPushButton("Browse...")
        output_folder_btn.clicked.connect(self._select_output_folder)
        layout.addWidget(output_folder_btn, 1, 2)

        layout.setColumnStretch(1, 1)  # Make labels expandable
        group.setLayout(layout)

        return group

    def _create_hardware_section(self):
        """Create the hardware status section."""
        group = QGroupBox("Hardware Status")
        group.setStyleSheet("QGroupBox { font-weight: bold; }")

        layout = QHBoxLayout()

        # Hardware status label
        self.hardware_status_label = QLabel("Checking...")
        self.hardware_status_label.setStyleSheet(
            "background-color: white; padding: 8px; border: 1px solid #ccc; "
            "border-radius: 3px; font-size: 11pt;"
        )
        layout.addWidget(self.hardware_status_label, stretch=1)

        # Refresh button
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self._detect_hardware)
        layout.addWidget(refresh_btn)

        # Use simulated hardware checkbox/button
        self.simulated_btn = QPushButton("Use Simulated Hardware")
        self.simulated_btn.setCheckable(True)
        self.simulated_btn.clicked.connect(self._toggle_simulated_hardware)
        layout.addWidget(self.simulated_btn)

        group.setLayout(layout)

        return group

    def _create_calibration_section(self):
        """Create the calibration section."""
        group = QGroupBox("Calibration")
        group.setStyleSheet("QGroupBox { font-weight: bold; }")

        layout = QGridLayout()
        layout.setSpacing(10)

        # Calibration file status
        layout.addWidget(QLabel("Calibration File:"), 0, 0)
        self.calibration_status_label = QLabel("No calibration loaded")
        self.calibration_status_label.setStyleSheet(
            "background-color: white; padding: 5px; border: 1px solid #ccc; "
            "border-radius: 3px; color: #d00;"
        )
        layout.addWidget(self.calibration_status_label, 0, 1)

        # Calibration buttons
        self.calibrate_btn = QPushButton("Calibrate Laser")
        self.calibrate_btn.clicked.connect(self._start_calibration)
        self.calibrate_btn.setStyleSheet(
            "QPushButton { font-size: 10pt; padding: 8px; }"
        )
        layout.addWidget(self.calibrate_btn, 1, 0)

        self.load_calibration_btn = QPushButton("Load Calibration File")
        self.load_calibration_btn.clicked.connect(self._load_calibration)
        self.load_calibration_btn.setStyleSheet(
            "QPushButton { font-size: 10pt; padding: 8px; }"
        )
        layout.addWidget(self.load_calibration_btn, 1, 1)

        layout.setColumnStretch(1, 1)
        group.setLayout(layout)

        return group

    def _create_action_buttons(self):
        """Create the main action buttons."""
        layout = QHBoxLayout()
        layout.setSpacing(20)

        # Start detection button (main action)
        self.start_btn = QPushButton("Start Detection")
        self.start_btn.setEnabled(False)  # Disabled until calibration is loaded
        self.start_btn.clicked.connect(self._on_start_detection)
        self.start_btn.setStyleSheet(
            "QPushButton { font-size: 14pt; padding: 15px; font-weight: bold; "
            "background-color: #4CAF50; color: white; border-radius: 5px; }"
            "QPushButton:hover { background-color: #45a049; }"
            "QPushButton:disabled { background-color: #cccccc; color: #666666; }"
        )

        # Exit button
        exit_btn = QPushButton("Exit")
        exit_btn.clicked.connect(self.close)
        exit_btn.setStyleSheet(
            "QPushButton { font-size: 12pt; padding: 10px; }"
        )

        layout.addStretch()
        layout.addWidget(exit_btn)
        layout.addWidget(self.start_btn)
        layout.addStretch()

        return layout

    def _select_watch_folder(self):
        """Open dialog to select watch folder."""
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Watch Folder",
            str(Path.home()),
            QFileDialog.ShowDirsOnly
        )

        if folder:
            self.watch_folder = Path(folder)
            self.watch_folder_label.setText(str(self.watch_folder))
            self.watch_folder_label.setStyleSheet(
                "background-color: #e8f5e9; padding: 5px; border: 1px solid #4CAF50; "
                "border-radius: 3px;"
            )
            self._update_status(f"Watch folder set to: {self.watch_folder}")

            # If output folder not set, default to watch folder
            if self.output_folder is None:
                self.output_folder = self.watch_folder
                self.output_folder_label.setText("Same as watch folder")

    def _select_output_folder(self):
        """Open dialog to select output folder."""
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Output Folder",
            str(self.watch_folder) if self.watch_folder else str(Path.home()),
            QFileDialog.ShowDirsOnly
        )

        if folder:
            self.output_folder = Path(folder)
            self.output_folder_label.setText(str(self.output_folder))
            self.output_folder_label.setStyleSheet(
                "background-color: #e8f5e9; padding: 5px; border: 1px solid #4CAF50; "
                "border-radius: 3px;"
            )
            self._update_status(f"Output folder set to: {self.output_folder}")

    def _detect_hardware(self):
        """Detect if hardware is available."""
        self._update_status("Detecting hardware...")

        try:
            # Try to import nidaqmx and check for devices
            import nidaqmx.system
            system = nidaqmx.system.System.local()
            devices = system.devices

            if len(devices) > 0:
                self.hardware_detected = True
                self.hardware_device = devices[0].name
                self.hardware_status_label.setText(
                    f"✓ Hardware detected: {self.hardware_device}"
                )
                self.hardware_status_label.setStyleSheet(
                    "background-color: #e8f5e9; padding: 8px; border: 1px solid #4CAF50; "
                    "border-radius: 3px; font-size: 11pt; color: #2e7d32;"
                )
                self.simulated_btn.setChecked(False)
                self._update_status(f"Hardware detected: {self.hardware_device}")
            else:
                self._no_hardware_found()

        except ImportError:
            self._update_status("NI-DAQmx not installed")
            self.hardware_status_label.setText(
                "⚠ NI-DAQmx not installed (using simulated hardware)"
            )
            self.hardware_status_label.setStyleSheet(
                "background-color: #fff3e0; padding: 8px; border: 1px solid #ff9800; "
                "border-radius: 3px; font-size: 11pt; color: #e65100;"
            )
            self.hardware_detected = False
            self.simulated_btn.setChecked(True)

        except Exception as e:
            self._no_hardware_found()
            self._update_status(f"Hardware detection error: {e}")

    def _no_hardware_found(self):
        """Handle case when no hardware is found."""
        self.hardware_detected = False
        self.hardware_device = None
        self.hardware_status_label.setText("✗ No hardware detected (using simulated)")
        self.hardware_status_label.setStyleSheet(
            "background-color: #fff3e0; padding: 8px; border: 1px solid #ff9800; "
            "border-radius: 3px; font-size: 11pt; color: #e65100;"
        )
        self.simulated_btn.setChecked(True)
        self._update_status("No hardware detected - will use simulated hardware")

    def _toggle_simulated_hardware(self):
        """Toggle between real and simulated hardware."""
        if self.simulated_btn.isChecked():
            self.hardware_detected = False
            self.hardware_device = None
            self.hardware_status_label.setText("Using simulated hardware")
            self.hardware_status_label.setStyleSheet(
                "background-color: #e3f2fd; padding: 8px; border: 1px solid #2196F3; "
                "border-radius: 3px; font-size: 11pt; color: #1565c0;"
            )
            self._update_status("Switched to simulated hardware mode")
        else:
            self._detect_hardware()

    def _load_calibration(self):
        """Load a calibration file."""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Calibration File",
            str(Path.cwd()),
            "JSON Files (*.json);;All Files (*)"
        )

        if file_path:
            calibration_path = Path(file_path)
            if calibration_path.exists():
                self.calibration_file = calibration_path
                self.calibration_status_label.setText(f"✓ Loaded: {calibration_path.name}")
                self.calibration_status_label.setStyleSheet(
                    "background-color: #e8f5e9; padding: 5px; border: 1px solid #4CAF50; "
                    "border-radius: 3px; color: #2e7d32;"
                )
                self._update_status(f"Calibration loaded: {calibration_path.name}")

                # Enable start button if calibration is loaded AND watch folder is set
                self._update_start_button()

                # Show reminder if watch folder is not set
                if self.watch_folder is None:
                    QMessageBox.information(
                        self,
                        "Watch Folder Required",
                        "Calibration loaded successfully!\n\n"
                        "To enable the 'Start Detection' button, please also select a watch folder.\n\n"
                        "The watch folder is where NIS Elements saves images during live detection."
                    )
            else:
                QMessageBox.warning(
                    self,
                    "File Not Found",
                    f"Calibration file not found: {calibration_path}"
                )

    def _start_calibration(self):
        """Start the calibration process."""
        # Check if watch folder is set
        if self.watch_folder is None:
            QMessageBox.warning(
                self,
                "Watch Folder Required",
                "Please select a watch folder before calibrating.\n\n"
                "The calibration process needs to monitor this folder for images "
                "taken during calibration."
            )
            return

        # Check if folder exists
        if not self.watch_folder.exists():
            QMessageBox.warning(
                self,
                "Folder Not Found",
                f"Watch folder does not exist:\n{self.watch_folder}\n\n"
                "Please select a valid folder."
            )
            return

        # Show confirmation dialog
        msg = QMessageBox()
        msg.setIcon(QMessageBox.Information)
        msg.setWindowTitle("Start Calibration")
        msg.setText("Ready to start laser calibration")
        msg.setInformativeText(
            "The calibration process will:\n\n"
            "1. Fire the laser at 4 different positions\n"
            "2. Wait for you to take an image at each position\n"
            "3. Ask you to click on the laser spot in each image\n"
            "4. Calculate and save the calibration\n\n"
            "Make sure:\n"
            "• NIS is set to save images to the watch folder\n"
            "• The laser filter is removed so the laser is visible\n"
            "• You are ready to take images"
        )
        msg.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)

        if msg.exec() == QMessageBox.Ok:
            self._run_calibration()

    def _run_calibration(self):
        """Run the calibration workflow in a background thread."""
        from autoTACSI.hardware.galvo_controller import GalvoController, GalvoControllerSimulated

        self._update_status("Starting calibration...")

        # Store galvo reference for cleanup
        self._calibration_galvo = None
        self._calibration_worker = None

        try:
            # Create galvo controller
            if self.hardware_detected and self.hardware_device:
                self._calibration_galvo = GalvoController(device=self.hardware_device)
            else:
                # Use simulated hardware
                QMessageBox.information(
                    self,
                    "Simulated Mode",
                    "Running calibration in simulated mode.\n\n"
                    "This will simulate the laser positions, but you'll still need to:\n"
                    "• Have images in the watch folder\n"
                    "• Click on positions in the images"
                )
                self._calibration_galvo = GalvoControllerSimulated()

            # Disable calibrate button while calibration is running
            self.calibrate_btn.setEnabled(False)

            # Create worker thread
            self._calibration_worker = CalibrationWorker(
                galvo=self._calibration_galvo,
                watch_folder=self.watch_folder,
                parent=self
            )

            # Connect signals
            self._calibration_worker.finished.connect(self._on_calibration_success)
            self._calibration_worker.error.connect(self._on_calibration_error)
            self._calibration_worker.status_update.connect(self._update_status)

            # Create a non-modal progress dialog so GUI stays responsive
            self._calibration_progress = QProgressDialog(
                "Calibration in progress...\n\n"
                "Check console for instructions and watch for dialog windows.",
                "Cancel", 0, 0, self
            )
            self._calibration_progress.setWindowTitle("Calibration Running")
            self._calibration_progress.setMinimumDuration(0)
            self._calibration_progress.setModal(False)  # Non-modal so dialogs work
            self._calibration_progress.canceled.connect(self._on_calibration_cancelled)
            self._calibration_progress.show()

            # Start calibration in background thread
            self._calibration_worker.start()

        except Exception as e:
            self._update_status(f"Calibration error: {e}")
            QMessageBox.critical(
                self,
                "Calibration Error",
                f"An error occurred during calibration setup:\n\n{e}"
            )
            self._cleanup_calibration()

    def _on_calibration_success(self, transform):
        """Handle successful calibration completion."""
        # Disconnect and close progress dialog to prevent spurious canceled signal
        if hasattr(self, '_calibration_progress'):
            # Disconnect canceled signal first to prevent it firing when we close the dialog
            try:
                self._calibration_progress.canceled.disconnect(self._on_calibration_cancelled)
            except:
                pass  # Ignore if already disconnected
            self._calibration_progress.close()

        # Update UI
        self.calibration_file = Path("calibration.json")
        self.calibration_status_label.setText(f"✓ Calibration complete: {self.calibration_file.name}")
        self.calibration_status_label.setStyleSheet(
            "background-color: #e8f5e9; padding: 5px; border: 1px solid #4CAF50; "
            "border-radius: 3px; color: #2e7d32;"
        )
        self._update_status("Calibration completed successfully!")
        self._update_start_button()

        # Re-enable calibrate button
        self.calibrate_btn.setEnabled(True)

        # Show success message
        QMessageBox.information(
            self,
            "Calibration Complete",
            f"Calibration saved to: {self.calibration_file}\n\n"
            "You can now start detection."
        )

        # Clean up
        self._cleanup_calibration()

    def _on_calibration_error(self, error_msg):
        """Handle calibration error."""
        # Disconnect and close progress dialog to prevent spurious canceled signal
        if hasattr(self, '_calibration_progress'):
            # Disconnect canceled signal first to prevent it firing when we close the dialog
            try:
                self._calibration_progress.canceled.disconnect(self._on_calibration_cancelled)
            except:
                pass  # Ignore if already disconnected
            self._calibration_progress.close()

        # Re-enable calibrate button
        self.calibrate_btn.setEnabled(True)

        self._update_status(f"Calibration error: {error_msg}")

        QMessageBox.warning(
            self,
            "Calibration Failed",
            f"Calibration was cancelled or failed:\n\n{error_msg}\n\n"
            "Please try again or load an existing calibration file."
        )

        # Clean up
        self._cleanup_calibration()

    def _on_calibration_cancelled(self):
        """Handle calibration cancellation."""
        # Try to stop the worker thread
        if hasattr(self, '_calibration_worker') and self._calibration_worker is not None:
            # Already handled here; don't also report it as an error
            self._calibration_worker.error.disconnect(self._on_calibration_error)
            self._calibration_worker.finished.disconnect(self._on_calibration_success)

            # Laser off first, then let the worker finish
            if self._calibration_galvo is not None:
                self._calibration_galvo.emergency_stop()
            self._calibration_worker.cancel()
            self._calibration_worker.wait(1000)  # Wait up to 1 second

        # Re-enable calibrate button
        self.calibrate_btn.setEnabled(True)

        self._update_status("Calibration cancelled by user")

        # Clean up
        self._cleanup_calibration()

    def closeEvent(self, event):
        """Never leave the laser on if the window is closed during calibration."""
        if getattr(self, '_calibration_worker', None) is not None:
            self._calibration_progress.close()
            self._on_calibration_cancelled()
        event.accept()

    def _cleanup_calibration(self):
        """Clean up calibration resources."""
        import gc

        # Prevent double-cleanup with a flag
        if hasattr(self, '_cleanup_in_progress') and self._cleanup_in_progress:
            print("[Startup] Cleanup already in progress, skipping...")
            return

        self._cleanup_in_progress = True

        try:
            print("[Startup] Starting calibration cleanup...")

            # Clean up worker thread
            if hasattr(self, '_calibration_worker') and self._calibration_worker is not None:
                if self._calibration_worker.isRunning():
                    print("[Startup] Waiting for worker thread to finish...")
                    self._calibration_worker.cancel()
                    self._calibration_worker.wait(2000)

                # Clear the worker's reference to the galvo before deleting the worker
                if hasattr(self._calibration_worker, 'galvo'):
                    self._calibration_worker.galvo = None

                self._calibration_worker = None

            # Clean up galvo
            if hasattr(self, '_calibration_galvo') and self._calibration_galvo is not None:
                print("[Startup] Closing galvo controller...")
                self._calibration_galvo.close()
                del self._calibration_galvo
                self._calibration_galvo = None

            # Force release the singleton to ensure no stale references remain
            from autoTACSI.hardware.galvo_controller import GalvoController
            print("[Startup] Forcing singleton release...")
            GalvoController.release_singleton()

            # Force garbage collection to ensure the old instance is truly gone
            print("[Startup] Running garbage collection...")
            gc.collect()

            # Verify singleton is actually None
            if GalvoController._instance is not None:
                print(f"[Startup] WARNING: Singleton still exists after cleanup: {GalvoController._instance}")
                # Try one more time
                GalvoController._instance = None
                gc.collect()
            else:
                print("[Startup] ✓ Singleton successfully released")

        except Exception as e:
            print(f"[Startup] Warning: Error during calibration cleanup: {e}")
            import traceback
            traceback.print_exc()
        finally:
            self._cleanup_in_progress = False

    def _update_start_button(self):
        """Update the start button enabled state."""
        # Enable start button if calibration is loaded
        can_start = self.calibration_file is not None and self.watch_folder is not None

        # Debug output
        print(f"[Startup] _update_start_button called:")
        print(f"  calibration_file: {self.calibration_file}")
        print(f"  watch_folder: {self.watch_folder}")
        print(f"  can_start: {can_start}")

        self.start_btn.setEnabled(can_start)

        if can_start:
            self._update_status("Ready to start detection")
        elif self.calibration_file is None:
            self._update_status("Load or create a calibration to continue")
        elif self.watch_folder is None:
            self._update_status("Select a watch folder to continue")

    def _on_start_detection(self):
        """Handle start detection button click."""
        if self.watch_folder is None:
            QMessageBox.warning(
                self,
                "Watch Folder Required",
                "Please select a watch folder before starting detection."
            )
            return

        if self.calibration_file is None:
            QMessageBox.warning(
                self,
                "Calibration Required",
                "Please load or create a calibration before starting detection."
            )
            return

        # Prepare configuration
        config = {
            'watch_folder': self.watch_folder,
            'output_folder': self.output_folder or self.watch_folder,
            'calibration_file': self.calibration_file,
            'hardware_detected': self.hardware_detected,
            'hardware_device': self.hardware_device,
            'use_simulated': not self.hardware_detected or self.simulated_btn.isChecked()
        }

        # Emit signal to launch main viewer
        self.start_detection.emit(config)

        # Hide this window (don't close, so we can show it again if needed)
        self.hide()

    def _update_status(self, message):
        """Update the status label."""
        self.status_label.setText(message)
        print(f"[Startup] {message}")
