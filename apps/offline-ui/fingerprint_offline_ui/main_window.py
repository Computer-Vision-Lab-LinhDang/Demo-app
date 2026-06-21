import json
import os
import time
from pathlib import Path

from PyQt5.QtCore import Qt, QThreadPool
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QPushButton,
    QPlainTextEdit,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .services.edge_cli_client import EdgeCliClient
from .services.sensor_stream_service import SensorStreamService
from .state import UiState
from .workers import CommandWorker


class MainWindow(QMainWindow):
    def __init__(self, client=None, auto_refresh=True):
        super().__init__()
        self.client = client or EdgeCliClient()
        self.state = UiState()
        self.thread_pool = QThreadPool.globalInstance()
        self.active_workers = []
        self.enroll_captures = []
        self.enroll_captures_by_finger = {}
        self.enroll_finger_queue = []
        self.enroll_current_queue_index = 0
        self.enroll_subject_id = ""
        self.enroll_finger_id = ""
        self.enrollment_index = []
        self.selected_subject_id = ""
        self.identify_last_result = None
        self.sensor_stream = None
        self._last_stream_frame = None
        self.setWindowTitle("Fingerprint Edge Offline")
        self.resize(1220, 780)
        self._build_ui()
        self._apply_recognition_model_selection(update_event=False)
        self._apply_style()
        if auto_refresh:
            self.refresh_status()

    def _build_ui(self):
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        self.status_strip = self._build_status_strip()
        layout.addWidget(self.status_strip)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_live_tab(), "Live")
        self.tabs.addTab(self._build_enrollment_tab(), "Enroll")
        self.database_tab_index = self.tabs.addTab(self._build_database_tab(), "Database")
        self.tabs.addTab(self._build_verify_tab(), "Verify")
        self.tabs.addTab(self._build_identify_tab(), "Identify")
        self.tabs.addTab(self._build_device_tab(), "Device")
        self.tabs.addTab(self._build_sync_tab(), "Sync")
        self.tabs.addTab(self._build_settings_tab(), "Settings")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self.tabs, 1)

        self.event_label = QLabel("Ready")
        self.event_label.setObjectName("eventLabel")
        layout.addWidget(self.event_label)

        self.setCentralWidget(root)

    def _build_status_strip(self):
        frame = QFrame()
        frame.setObjectName("statusStrip")
        layout = QGridLayout(frame)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setHorizontalSpacing(18)
        layout.setVerticalSpacing(6)

        self.device_label = QLabel("Device: -")
        self.mode_label = QLabel("Mode: offline_standalone")
        self.health_label = QLabel("Health: unknown")
        self.sensor_label = QLabel("Sensor: unknown")
        self.model_label = QLabel("Model: -")
        self.sync_label = QLabel("Sync: pending 0")

        for col, widget in enumerate(
            [
                self.device_label,
                self.mode_label,
                self.health_label,
                self.sensor_label,
                self.model_label,
                self.sync_label,
            ]
        ):
            widget.setObjectName("statusPill")
            layout.addWidget(widget, 0, col)

        layout.setColumnStretch(6, 1)
        return frame

    def _build_live_tab(self):
        tab = QWidget()
        layout = QGridLayout(tab)
        layout.setColumnStretch(0, 2)
        layout.setColumnStretch(1, 1)

        preview = QGroupBox("Capture Preview")
        preview_layout = QVBoxLayout(preview)
        self.preview_label = QLabel("No preview")
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setObjectName("previewBox")
        preview_layout.addWidget(self.preview_label, 1)

        buttons = QHBoxLayout()
        self.live_status_btn = QPushButton("Refresh Status")
        self.live_probe_btn = QPushButton("Run Probe")
        self.live_preview_btn = QPushButton("Start Preview")
        self.live_capture_btn = QPushButton("Test Capture")
        self.live_status_btn.clicked.connect(self.refresh_status)
        self.live_probe_btn.clicked.connect(self.run_sensor_probe)
        self.live_preview_btn.clicked.connect(self.toggle_sensor_preview)
        self.live_capture_btn.clicked.connect(self.test_capture)
        buttons.addWidget(self.live_status_btn)
        buttons.addWidget(self.live_probe_btn)
        buttons.addWidget(self.live_preview_btn)
        buttons.addWidget(self.live_capture_btn)
        preview_layout.addLayout(buttons)
        layout.addWidget(preview, 0, 0)

        side = QGroupBox("Runtime State")
        side_layout = QVBoxLayout(side)
        self.live_summary = QPlainTextEdit()
        self.live_summary.setReadOnly(True)
        side_layout.addWidget(self.live_summary)
        layout.addWidget(side, 0, 1)
        return tab

    def _build_enrollment_tab(self):
        tab = QWidget()
        layout = QGridLayout(tab)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 2)

        form_box = QGroupBox("Enrollment Session")
        form = QFormLayout(form_box)
        self.subject_input = QLineEdit()
        self.subject_input.setPlaceholderText("person-001")
        self.finger_combo = QComboBox()
        for finger_id, finger_name in FINGER_OPTIONS:
            self.finger_combo.addItem("{} - {}".format(finger_id, finger_name), finger_id)
        self.capture_duration = QDoubleSpinBox()
        self.capture_duration.setRange(1.0, 20.0)
        self.capture_duration.setSingleStep(0.5)
        self.capture_duration.setValue(4.0)
        self.enroll_capture_btn = QPushButton("Capture Sample 1")
        self.enroll_capture_btn.clicked.connect(self.capture_enrollment)
        self.add_finger_btn = QPushButton("Add Selected Finger")
        self.add_finger_btn.clicked.connect(self.add_enroll_finger)
        self.clear_queue_btn = QPushButton("Clear Queue")
        self.clear_queue_btn.clicked.connect(self.clear_enroll_queue)
        self.enroll_queue_list = QListWidget()
        self.enroll_queue_list.setMaximumHeight(150)
        self.enroll_reset_btn = QPushButton("Reset Session")
        self.enroll_reset_btn.clicked.connect(self.reset_enrollment_session)
        queue_buttons = QHBoxLayout()
        queue_buttons.addWidget(self.add_finger_btn)
        queue_buttons.addWidget(self.clear_queue_btn)
        form.addRow("Person ID", self.subject_input)
        form.addRow("Finger", self.finger_combo)
        form.addRow("", queue_buttons)
        form.addRow("Selected", self.enroll_queue_list)
        form.addRow("Duration", self.capture_duration)
        form.addRow("", self.enroll_capture_btn)
        form.addRow("", self.enroll_reset_btn)
        layout.addWidget(form_box, 0, 0)

        result_box = QGroupBox("Capture Results")
        result_layout = QVBoxLayout(result_box)
        self.enroll_instruction = QLabel("Enter ID, select finger, then capture 2 samples.")
        self.enroll_instruction.setWordWrap(True)
        result_layout.addWidget(self.enroll_instruction)

        self.enroll_live_preview = QLabel("Start preview to position finger")
        self.enroll_live_preview.setAlignment(Qt.AlignCenter)
        self.enroll_live_preview.setObjectName("enrollLivePreview")
        result_layout.addWidget(self.enroll_live_preview)
        enroll_preview_actions = QHBoxLayout()
        self.enroll_preview_btn = QPushButton("Start Preview")
        self.enroll_preview_btn.clicked.connect(self.toggle_sensor_preview)
        enroll_preview_actions.addWidget(self.enroll_preview_btn)
        enroll_preview_actions.addStretch(1)
        result_layout.addLayout(enroll_preview_actions)

        sample_grid = QGridLayout()
        self.enroll_sample_labels = []
        self.enroll_sample_meta = []
        for index in range(2):
            title = QLabel("Sample {}".format(index + 1))
            title.setObjectName("sampleTitle")
            image = QLabel("Pending")
            image.setAlignment(Qt.AlignCenter)
            image.setObjectName("sampleSlot")
            meta = QLabel("quality: - | PAD: -")
            meta.setAlignment(Qt.AlignCenter)
            meta.setObjectName("sampleMeta")
            sample_grid.addWidget(title, 0, index)
            sample_grid.addWidget(image, 1, index)
            sample_grid.addWidget(meta, 2, index)
            self.enroll_sample_labels.append(image)
            self.enroll_sample_meta.append(meta)
        result_layout.addLayout(sample_grid)

        self.capture_result = QPlainTextEdit()
        self.capture_result.setReadOnly(True)
        self.capture_result.setVisible(False)
        result_layout.addWidget(self.capture_result)
        layout.addWidget(result_box, 0, 1)
        return tab

    def _build_database_tab(self):
        tab = QWidget()
        layout = QGridLayout(tab)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 3)

        ids_box = QGroupBox("Registered IDs")
        ids_layout = QVBoxLayout(ids_box)
        ids_actions = QHBoxLayout()
        self.database_refresh_btn = QPushButton("Refresh")
        self.database_refresh_btn.clicked.connect(self.refresh_enrollments)
        self.database_count_label = QLabel("0 IDs")
        ids_actions.addWidget(self.database_refresh_btn)
        ids_actions.addWidget(self.database_count_label)
        ids_actions.addStretch(1)
        ids_layout.addLayout(ids_actions)

        self.subject_table = QTableWidget(0, 4)
        self.subject_table.setHorizontalHeaderLabels(["ID", "Fingers", "Samples", "Updated"])
        self.subject_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.subject_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.subject_table.horizontalHeader().setStretchLastSection(True)
        self.subject_table.cellClicked.connect(self._on_subject_row_selected)
        ids_layout.addWidget(self.subject_table, 1)
        layout.addWidget(ids_box, 0, 0)

        samples_box = QGroupBox("Fingerprint Images")
        samples_layout = QVBoxLayout(samples_box)
        self.selected_subject_label = QLabel("Select an ID")
        self.selected_subject_label.setObjectName("sectionLead")
        samples_layout.addWidget(self.selected_subject_label)
        self.sample_table = QTableWidget(0, 6)
        self.sample_table.setHorizontalHeaderLabels(["Image", "Finger", "Sample ID", "Capture", "Quality", "Path"])
        self.sample_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.sample_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.sample_table.horizontalHeader().setStretchLastSection(True)
        samples_layout.addWidget(self.sample_table, 1)
        layout.addWidget(samples_box, 0, 1)
        return tab

    def _build_verify_tab(self):
        tab = QWidget()
        layout = QGridLayout(tab)
        layout.setColumnStretch(0, 2)
        layout.setColumnStretch(1, 1)

        probe_box = QGroupBox("Verification Probe")
        probe_layout = QVBoxLayout(probe_box)
        self.verify_preview_label = QLabel("Start preview to position finger")
        self.verify_preview_label.setAlignment(Qt.AlignCenter)
        self.verify_preview_label.setObjectName("verifyPreview")
        self.verify_preview_label.setFixedSize(620, 360)
        probe_layout.addWidget(self.verify_preview_label, alignment=Qt.AlignCenter)

        verify_actions = QHBoxLayout()
        self.verify_preview_btn = QPushButton("Start Preview")
        self.verify_preview_btn.clicked.connect(self.toggle_sensor_preview)
        self.verify_button = QPushButton("Capture & Verify")
        self.verify_button.clicked.connect(self.run_verify_match)
        verify_actions.addWidget(self.verify_preview_btn)
        verify_actions.addWidget(self.verify_button)
        verify_actions.addStretch(1)
        probe_layout.addLayout(verify_actions)
        layout.addWidget(probe_box, 0, 0)

        form_box = QGroupBox("Claim")
        form = QFormLayout(form_box)
        self.verify_subject = QLineEdit()
        self.verify_subject.setPlaceholderText("person-001")
        self.verify_finger = QComboBox()
        for finger_id, finger_name in FINGER_OPTIONS:
            self.verify_finger.addItem("{} - {}".format(finger_id, finger_name), finger_id)
        self.verify_threshold = QDoubleSpinBox()
        self.verify_threshold.setRange(0.0, 1.0)
        self.verify_threshold.setSingleStep(0.01)
        self.verify_threshold.setValue(0.5)
        self.verify_capture_duration = QDoubleSpinBox()
        self.verify_capture_duration.setRange(1.0, 20.0)
        self.verify_capture_duration.setSingleStep(0.5)
        self.verify_capture_duration.setValue(4.0)
        form.addRow("Claimed ID", self.verify_subject)
        form.addRow("Finger", self.verify_finger)
        form.addRow("Capture duration", self.verify_capture_duration)
        form.addRow("Threshold", self.verify_threshold)

        image_row = QHBoxLayout()
        verify_probe_col = QVBoxLayout()
        verify_probe_col.addWidget(QLabel("Captured"), alignment=Qt.AlignCenter)
        self.verify_probe_label = QLabel("No probe")
        self.verify_probe_label.setAlignment(Qt.AlignCenter)
        self.verify_probe_label.setObjectName("verifyProbe")
        self.verify_probe_label.setFixedSize(180, 180)
        verify_probe_col.addWidget(self.verify_probe_label, alignment=Qt.AlignCenter)
        image_row.addLayout(verify_probe_col)

        verify_match_col = QVBoxLayout()
        verify_match_col.addWidget(QLabel("Registered"), alignment=Qt.AlignCenter)
        self.verify_match_label = QLabel("No match")
        self.verify_match_label.setAlignment(Qt.AlignCenter)
        self.verify_match_label.setObjectName("verifyMatch")
        self.verify_match_label.setFixedSize(180, 180)
        verify_match_col.addWidget(self.verify_match_label, alignment=Qt.AlignCenter)
        image_row.addLayout(verify_match_col)
        form.addRow("Images", image_row)

        self.verify_decision_label = QLabel("No verification result")
        self.verify_decision_label.setWordWrap(True)
        self.verify_decision_label.setObjectName("verifyDecision")
        form.addRow("Decision", self.verify_decision_label)
        layout.addWidget(form_box, 0, 1)

        self.verify_result = self._read_only_json_box()
        self.verify_result.setVisible(False)
        layout.addWidget(self.verify_result, 1, 0, 1, 2)
        return tab

    def _build_identify_tab(self):
        tab = QWidget()
        layout = QGridLayout(tab)
        layout.setColumnStretch(0, 2)
        layout.setColumnStretch(1, 1)

        probe_box = QGroupBox("Identification Probe")
        probe_layout = QVBoxLayout(probe_box)
        self.identify_preview_label = QLabel("Start preview to position finger")
        self.identify_preview_label.setAlignment(Qt.AlignCenter)
        self.identify_preview_label.setObjectName("identifyPreview")
        self.identify_preview_label.setFixedSize(620, 360)
        probe_layout.addWidget(self.identify_preview_label, 1, alignment=Qt.AlignCenter)

        probe_actions = QHBoxLayout()
        self.identify_preview_btn = QPushButton("Start Preview")
        self.identify_preview_btn.clicked.connect(self.toggle_sensor_preview)
        self.identify_button = QPushButton("Capture & Identify")
        self.identify_button.clicked.connect(self.run_identify_match)
        probe_actions.addWidget(self.identify_preview_btn)
        probe_actions.addWidget(self.identify_button)
        probe_actions.addStretch(1)
        probe_layout.addLayout(probe_actions)
        layout.addWidget(probe_box, 0, 0)

        controls_box = QGroupBox("Search Controls")
        controls = QFormLayout(controls_box)
        self.identify_topk = QSpinBox()
        self.identify_topk.setRange(1, 50)
        self.identify_topk.setValue(5)
        self.identify_threshold = QDoubleSpinBox()
        self.identify_threshold.setRange(0.0, 1.0)
        self.identify_threshold.setSingleStep(0.01)
        self.identify_threshold.setValue(0.5)
        self.identify_capture_duration = QDoubleSpinBox()
        self.identify_capture_duration.setRange(1.0, 20.0)
        self.identify_capture_duration.setSingleStep(0.5)
        self.identify_capture_duration.setValue(4.0)
        controls.addRow("Capture duration", self.identify_capture_duration)
        controls.addRow("Top K", self.identify_topk)
        controls.addRow("Decision threshold", self.identify_threshold)

        image_row = QHBoxLayout()
        identify_probe_col = QVBoxLayout()
        identify_probe_col.addWidget(QLabel("Captured"), alignment=Qt.AlignCenter)
        self.identify_probe_label = QLabel("No probe")
        self.identify_probe_label.setAlignment(Qt.AlignCenter)
        self.identify_probe_label.setObjectName("identifyProbe")
        self.identify_probe_label.setFixedSize(180, 180)
        identify_probe_col.addWidget(self.identify_probe_label, alignment=Qt.AlignCenter)
        image_row.addLayout(identify_probe_col)

        identify_match_col = QVBoxLayout()
        identify_match_col.addWidget(QLabel("Best Match"), alignment=Qt.AlignCenter)
        self.identify_match_label = QLabel("No match")
        self.identify_match_label.setAlignment(Qt.AlignCenter)
        self.identify_match_label.setObjectName("identifyMatch")
        self.identify_match_label.setFixedSize(180, 180)
        identify_match_col.addWidget(self.identify_match_label, alignment=Qt.AlignCenter)
        image_row.addLayout(identify_match_col)
        controls.addRow("Images", image_row)
        self.identify_decision_label = QLabel("No identification result")
        self.identify_decision_label.setWordWrap(True)
        self.identify_decision_label.setObjectName("identifyDecision")
        controls.addRow("Result", self.identify_decision_label)
        layout.addWidget(controls_box, 0, 1)

        self.identify_table = QTableWidget(0, 5)
        self.identify_table.setHorizontalHeaderLabels(["Rank", "ID", "Finger", "Score", "Result"])
        self.identify_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.identify_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.identify_table, 1, 0, 1, 2)
        self.identify_result = self._read_only_json_box()
        self.identify_result.setVisible(False)
        layout.addWidget(self.identify_result, 2, 0, 1, 2)
        return tab

    def _build_device_tab(self):
        tab = QWidget()
        layout = QGridLayout(tab)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 1)

        actions = QGroupBox("Diagnostics")
        action_layout = QVBoxLayout(actions)
        self.device_status_btn = QPushButton("Refresh Status")
        self.device_probe_btn = QPushButton("Run Sensor Probe")
        self.device_status_btn.clicked.connect(self.refresh_status)
        self.device_probe_btn.clicked.connect(self.run_sensor_probe)
        action_layout.addWidget(self.device_status_btn)
        action_layout.addWidget(self.device_probe_btn)
        action_layout.addStretch(1)
        layout.addWidget(actions, 0, 0)

        self.device_json = self._read_only_json_box()
        layout.addWidget(self._wrap("Status JSON", self.device_json), 0, 1)
        return tab

    def _build_sync_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.sync_table = QTableWidget(0, 4)
        self.sync_table.setHorizontalHeaderLabels(["Event", "Status", "Retries", "Last Error"])
        self.sync_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.sync_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.sync_table)
        return tab

    def _build_settings_tab(self):
        tab = QWidget()
        layout = QGridLayout(tab)
        policy = QGroupBox("Policy")
        form = QFormLayout(policy)
        self.nfiq_threshold = QSpinBox()
        self.nfiq_threshold.setRange(0, 100)
        self.nfiq_threshold.setValue(40)
        self.pad_policy = QComboBox()
        self.pad_policy.addItems(["enabled", "disabled"])
        self.enhancement_policy = QComboBox()
        self.enhancement_policy.addItems(["auto", "always", "never"])
        form.addRow("NFIQ2 min", self.nfiq_threshold)
        form.addRow("PAD", self.pad_policy)
        form.addRow("Enhancement", self.enhancement_policy)
        layout.addWidget(policy, 0, 0)

        local = QGroupBox("Local")
        local_form = QFormLayout(local)
        self.feedback_sound = QComboBox()
        self.feedback_sound.addItems(["on", "off"])
        self.capture_timeout = QSpinBox()
        self.capture_timeout.setRange(5, 60)
        self.capture_timeout.setValue(15)
        local_form.addRow("Sound", self.feedback_sound)
        local_form.addRow("Capture timeout", self.capture_timeout)
        layout.addWidget(local, 0, 1)

        model = QGroupBox("Model")
        model_form = QFormLayout(model)
        self.recognition_model = QComboBox()
        self.recognition_model.addItem(
            "Jetson TRT v2",
            {
                "backend": "jetson_trt",
                "engine": "~/fingerprint-edge-artifacts/jetson-trt-v0/embedding/embedding_v2_fp16.engine",
            },
        )
        self.recognition_model.addItem(
            "Jetson TRT v1",
            {
                "backend": "jetson_trt",
                "engine": "~/fingerprint-edge-artifacts/jetson-trt-v0/embedding/embedding_v1_fp16.engine",
            },
        )
        self.recognition_model.addItem(
            "FLARE FDD",
            {
                "backend": "flare",
                "engine": "",
            },
        )
        self.recognition_model.currentIndexChanged.connect(self._apply_recognition_model_selection)
        model_form.addRow("Recognition", self.recognition_model)
        layout.addWidget(model, 1, 0, 1, 2)
        return tab

    def _apply_recognition_model_selection(self, _index=None, update_event=True):
        if not hasattr(self, "recognition_model"):
            return
        data = self.recognition_model.currentData() or {}
        backend = data.get("backend") or "jetson_trt"
        engine = data.get("engine")
        self.client.recognition_backend = backend
        if engine:
            self.client.jetson_trt_engine = Path(engine).expanduser()
        self._refresh_status_strip()
        if update_event and hasattr(self, "event_label"):
            self.event_label.setText("Model selected: {}".format(self.recognition_model.currentText()))

    def _selected_recognition_model_text(self):
        if hasattr(self, "recognition_model"):
            return self.recognition_model.currentText()
        return "-"

    def _wrap(self, title, widget):
        box = QGroupBox(title)
        layout = QVBoxLayout(box)
        layout.addWidget(widget)
        return box

    def _read_only_json_box(self):
        widget = QPlainTextEdit()
        widget.setReadOnly(True)
        widget.setLineWrapMode(QPlainTextEdit.NoWrap)
        return widget

    def refresh_status(self):
        self._run("status", self.client.status)

    def refresh_enrollments(self):
        self._run("list_enrollments", self.client.list_enrollments)

    def _on_tab_changed(self, index):
        if index == getattr(self, "database_tab_index", -1) and not self.enrollment_index:
            self.refresh_enrollments()

    def run_sensor_probe(self):
        self._run("sensor_probe", self.client.sensor_probe)

    def test_capture(self):
        self.stop_sensor_preview()
        self._run("live_capture", self.client.sensor_capture, "sensor-test", "10", "enroll", 4.0)

    def add_enroll_finger(self):
        finger_id = str(self.finger_combo.currentData() or "10")
        if finger_id not in self.enroll_finger_queue:
            self.enroll_finger_queue.append(finger_id)
        if not self.enroll_finger_id:
            self.enroll_finger_id = self._active_enroll_finger_id()
        self._load_current_finger_samples()
        self._update_enroll_queue_view()

    def clear_enroll_queue(self):
        if self.enroll_captures_by_finger:
            self.event_label.setText("Reset session before clearing a queue with captures")
            return
        self.enroll_finger_queue = []
        self.enroll_current_queue_index = 0
        self.enroll_finger_id = ""
        self._update_enroll_queue_view()
        self._clear_sample_slots()

    def capture_enrollment(self):
        subject_id = self.subject_input.text().strip()
        if not subject_id:
            self.event_label.setText("Person ID is required before enrollment capture")
            self.subject_input.setFocus()
            return
        finger_id = self._active_enroll_finger_id()
        if not finger_id:
            self.add_enroll_finger()
            finger_id = self._active_enroll_finger_id()
        if not self.enroll_captures_by_finger:
            self.enroll_subject_id = subject_id
        elif subject_id != self.enroll_subject_id:
            self.event_label.setText("Reset session before changing subject")
            return
        self.enroll_finger_id = finger_id
        self.enroll_captures = self.enroll_captures_by_finger.setdefault(finger_id, [])
        if len(self.enroll_captures) >= 2:
            self.event_label.setText("Two samples already captured for this finger")
            return
        self.stop_sensor_preview()
        self._run(
            "enroll_capture",
            self.client.sensor_capture,
            subject_id,
            finger_id,
            "enroll",
            float(self.capture_duration.value()),
        )

    def reset_enrollment_session(self):
        self.enroll_captures = []
        self.enroll_captures_by_finger = {}
        self.enroll_finger_queue = []
        self.enroll_current_queue_index = 0
        self.enroll_subject_id = ""
        self.enroll_finger_id = ""
        self.enroll_capture_btn.setEnabled(True)
        self.enroll_capture_btn.setText("Capture Sample 1")
        self.enroll_instruction.setText("Enter ID, select finger, then capture 2 samples.")
        self._clear_sample_slots()
        self._update_enroll_queue_view()
        self.capture_result.clear()

    def _active_enroll_finger_id(self):
        if self.enroll_finger_queue:
            index = min(self.enroll_current_queue_index, len(self.enroll_finger_queue) - 1)
            return self.enroll_finger_queue[index]
        if self.enroll_finger_id:
            return self.enroll_finger_id
        return str(self.finger_combo.currentData() or "10")

    def _clear_sample_slots(self):
        for index, label in enumerate(self.enroll_sample_labels):
            label.clear()
            label.setText("Pending")
            self.enroll_sample_meta[index].setText("quality: - | PAD: -")

    def _load_current_finger_samples(self):
        self._clear_sample_slots()
        finger_id = self._active_enroll_finger_id()
        self.enroll_finger_id = finger_id
        self.enroll_captures = self.enroll_captures_by_finger.setdefault(finger_id, [])
        for index, result in enumerate(self.enroll_captures[:2]):
            image_path = capture_image_path(result)
            if image_path:
                set_label_image(self.enroll_sample_labels[index], image_path, 260, 260)
            self.enroll_sample_meta[index].setText(capture_meta_text(result))
        next_sample = min(len(self.enroll_captures) + 1, 2)
        self.enroll_capture_btn.setText("Capture Sample {}".format(next_sample))
        self.enroll_capture_btn.setEnabled(len(self.enroll_captures) < 2)
        if finger_id:
            self.enroll_instruction.setText(
                "{}: {} / 2 captures".format(selected_finger_label(finger_id), len(self.enroll_captures))
            )

    def _update_enroll_queue_view(self):
        self.enroll_queue_list.clear()
        fingers = self.enroll_finger_queue or [str(self.finger_combo.currentData() or "10")]
        for index, finger_id in enumerate(fingers):
            count = len(self.enroll_captures_by_finger.get(finger_id, []))
            marker = ">" if self.enroll_finger_queue and index == self.enroll_current_queue_index else " "
            self.enroll_queue_list.addItem("{} {} ({}/2)".format(marker, selected_finger_label(finger_id), min(count, 2)))

    def _advance_to_next_queued_finger(self):
        if not self.enroll_finger_queue:
            return False
        if self.enroll_current_queue_index < len(self.enroll_finger_queue) - 1:
            self.enroll_current_queue_index += 1
            self._load_current_finger_samples()
            self._update_enroll_queue_view()
            return True
        return False

    def toggle_sensor_preview(self):
        if self.sensor_stream is not None and self.sensor_stream.isRunning():
            self.stop_sensor_preview()
        else:
            self.start_sensor_preview()

    def start_sensor_preview(self):
        if self.sensor_stream is not None and self.sensor_stream.isRunning():
            return
        self.sensor_stream = SensorStreamService(
            project_root=str(self.client.project_root),
            python_executable=str(self.client.python_executable),
            driver_root=str(self.client.driver_root),
        )
        self.sensor_stream.preview_frame.connect(self._on_stream_frame)
        self.sensor_stream.finger_count_changed.connect(self._on_stream_finger_count)
        self.sensor_stream.finger_quality_changed.connect(self._on_stream_finger_quality)
        self.sensor_stream.device_opened.connect(self._on_stream_device_opened)
        self.sensor_stream.status_changed.connect(self._on_stream_status)
        self.sensor_stream.error_occurred.connect(self._on_stream_error)
        self.sensor_stream.finished.connect(self._on_stream_finished)
        self.sensor_stream.start()
        self._set_preview_button_text("Stop Preview")
        self.event_label.setText("preview starting")

    def stop_sensor_preview(self):
        if self.sensor_stream is None:
            return
        if self.sensor_stream.isRunning():
            self.sensor_stream.stop()
            self.sensor_stream.wait(3000)
        self._set_preview_button_text("Start Preview")

    def _set_preview_button_text(self, text):
        for button_name in ("live_preview_btn", "enroll_preview_btn", "verify_preview_btn", "identify_preview_btn"):
            button = getattr(self, button_name, None)
            if button is not None:
                button.setText(text)

    def _on_stream_frame(self, frame):
        self._last_stream_frame = frame
        stats = frame.get("stats") or {}
        self._render_frame(self.preview_label, frame, 640, 420)
        self._render_frame(self.enroll_live_preview, frame, 560, 260)
        self._render_frame(self.verify_preview_label, frame, 620, 360)
        self._render_frame(self.identify_preview_label, frame, 620, 360)
        self.live_summary.setPlainText(
            to_pretty_json(
                {
                    "preview": {
                        "width": frame.get("width"),
                        "height": frame.get("height"),
                        "preview_count": frame.get("preview_count"),
                        "mean": stats.get("mean"),
                        "stddev": stats.get("stddev"),
                    }
                }
            )
        )

    def _render_frame(self, label, frame, width, height):
        data = frame.get("data") or b""
        frame_width = int(frame.get("width") or 0)
        frame_height = int(frame.get("height") or 0)
        if not data or frame_width <= 0 or frame_height <= 0:
            return
        label._last_frame_data = data
        image = QImage(label._last_frame_data, frame_width, frame_height, frame_width, QImage.Format_Grayscale8)
        if image.isNull():
            return
        pixmap = QPixmap.fromImage(image.copy())
        if pixmap.isNull():
            return
        scaled = pixmap.scaled(width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if scaled.isNull():
            return
        label.clear()
        label._last_pixmap = scaled
        label.setPixmap(scaled)

    def _on_stream_finger_count(self, count):
        self.event_label.setText("preview finger count: {}".format(count))

    def _on_stream_finger_quality(self, qualities):
        if qualities:
            self.enroll_instruction.setText("Live quality: {}".format(", ".join(str(item) for item in qualities)))

    def _on_stream_device_opened(self, payload):
        info = payload.get("device_info") or {}
        serial = info.get("serial_number") or info.get("serial") or "-"
        self.event_label.setText("preview device opened: {}".format(serial))

    def _on_stream_status(self, message):
        self.event_label.setText(message)

    def _on_stream_error(self, message):
        self.event_label.setText("preview failed: {}".format(message))
        self._set_preview_button_text("Start Preview")

    def _on_stream_finished(self):
        self._set_preview_button_text("Start Preview")

    def run_verify_match(self):
        self._apply_recognition_model_selection(update_event=False)
        subject_id = self.verify_subject.text().strip()
        if not subject_id:
            self.event_label.setText("Claimed ID is required before verification")
            self.verify_subject.setFocus()
            return
        finger_id = str(self.verify_finger.currentData() or "")
        capture_duration = float(self.verify_capture_duration.value())
        threshold = float(self.verify_threshold.value())
        self.verify_decision_label.setText(
            "Capturing probe, then running 1:1 match with {}.".format(self._selected_recognition_model_text())
        )
        clear_image_label(self.verify_probe_label, "Capturing")
        clear_image_label(self.verify_match_label, "Waiting")
        self.stop_sensor_preview()
        self._run(
            "verify_capture_match",
            self._verify_capture_match_request,
            subject_id,
            finger_id,
            capture_duration,
            threshold,
        )

    def run_identify_match(self):
        self._apply_recognition_model_selection(update_event=False)
        capture_duration = float(self.identify_capture_duration.value())
        top_k = int(self.identify_topk.value())
        self.identify_decision_label.setText(
            "Capturing probe, then running 1:N match with {}.".format(self._selected_recognition_model_text())
        )
        clear_image_label(self.identify_probe_label, "Capturing")
        clear_image_label(self.identify_match_label, "Waiting")
        self.stop_sensor_preview()
        self._run("identify_capture_match", self._identify_capture_match_request, capture_duration, top_k)

    def _identify_capture_match_request(self, capture_duration, top_k):
        append_action_log("identify capture_start duration={} top_k={}".format(capture_duration, top_k))
        capture = self.client.sensor_capture_probe(
            mode="verify",
            capture_duration=capture_duration,
        )
        append_action_log(
            "identify capture_done ok={} image={}".format(
                capture.get("ok"),
                capture_image_path(capture) or "-",
            )
        )
        probe_image = capture_image_path(capture)
        result = {
            "capture": capture,
            "probe_image": probe_image,
            "match": None,
            "top_k": [],
        }
        if not capture.get("ok"):
            result["error"] = capture.get("error", "capture failed")
            return result
        if not probe_image:
            result["error"] = "capture did not return a saved probe image"
            return result
        append_action_log("identify match_start probe={}".format(probe_image))
        match = self.client.match_probe(probe_image, top_k)
        append_action_log("identify match_done rows={}".format(len(match.get("top_k") or [])))
        result["match"] = match
        result["top_k"] = match.get("top_k") or []
        return result

    def _verify_match_request(self):
        return self._verify_capture_match_request(
            self.verify_subject.text().strip(),
            str(self.verify_finger.currentData() or ""),
            float(self.verify_capture_duration.value()),
            float(self.verify_threshold.value()),
        )

    def _verify_capture_match_request(self, claimed, finger_id, capture_duration, threshold):
        append_action_log(
            "verify capture_start claimed={} finger={} duration={}".format(
                claimed,
                finger_id,
                capture_duration,
            )
        )
        capture = self.client.sensor_capture_probe(
            mode="verify",
            capture_duration=capture_duration,
        )
        append_action_log(
            "verify capture_done ok={} image={}".format(
                capture.get("ok"),
                capture_image_path(capture) or "-",
            )
        )
        probe_image = capture_image_path(capture)
        result = {
            "capture": capture,
            "probe_image": probe_image,
            "match": None,
            "top_k": [],
        }
        if not capture.get("ok"):
            result["error"] = capture.get("error", "capture failed")
            return result
        if not probe_image:
            result["error"] = "capture did not return a saved probe image"
            return result
        append_action_log(
            "verify match_start probe={} claimed={} finger={}".format(
                probe_image,
                claimed,
                finger_id,
            )
        )
        match = self.client.match_probe(
            probe_image,
            top_k=5,
            subject_id=claimed,
            finger_id=finger_id,
        )
        append_action_log("verify match_done rows={}".format(len(match.get("top_k") or [])))
        result["match"] = match
        result["top_k"] = match.get("top_k") or []
        top = (result.get("top_k") or [{}])[0]
        enrollment = top.get("enrollment") or {}
        score = float(top.get("score") or 0.0)
        matched_subject = enrollment.get("subject_id")
        result["verify_decision"] = {
            "claimed_subject_id": claimed,
            "matched_subject_id": matched_subject,
            "finger_id": finger_id,
            "score": score,
            "threshold": threshold,
            "decision": "match" if claimed and matched_subject == claimed and score >= threshold else "non_match",
        }
        return result

    def _run(self, name, fn, *args):
        self._set_busy(True)
        worker = CommandWorker(name, fn, *args)
        worker.signals.started.connect(self._on_worker_started)
        worker.signals.finished.connect(self._on_worker_finished)
        worker.signals.failed.connect(self._on_worker_failed)
        worker.signals.finished.connect(lambda *_args, worker=worker: self._release_worker(worker))
        worker.signals.failed.connect(lambda *_args, worker=worker: self._release_worker(worker))
        self.active_workers.append(worker)
        self.thread_pool.start(worker)

    def _release_worker(self, worker):
        if worker in self.active_workers:
            self.active_workers.remove(worker)

    def _on_worker_started(self, name):
        self.event_label.setText("{} started".format(name))

    def _on_worker_finished(self, name, result):
        if name == "status":
            self.state.status = result
            self.device_json.setPlainText(to_pretty_json(result))
        elif name == "sensor_probe":
            self.state.sensor_probe = result
            self.device_json.setPlainText(to_pretty_json(result))
        elif name == "live_capture":
            self.state.last_capture = result
            self._show_capture_on_live_tab(result)
        elif name == "enroll_capture":
            self.state.last_capture = result
            self._accept_enrollment_capture(result)
        elif name in ("verify_match", "verify_capture_match"):
            self._show_verification_result(result)
        elif name == "identify_capture_match":
            self._show_identification_result(result)
        elif name == "list_enrollments":
            self._set_enrollment_index(result.get("enrollments") or [])

        self.live_summary.setPlainText(self._summary_text())
        self._refresh_status_strip()
        self.event_label.setText("{} completed".format(name))
        self._set_busy(False)

    def _on_worker_failed(self, name, message):
        self.state.last_error = message
        self.event_label.setText("{} failed: {}".format(name, message))
        self.live_summary.setPlainText(self._summary_text())
        self._refresh_status_strip()
        self._set_busy(False)

    def _show_capture_on_live_tab(self, result):
        path = capture_image_path(result)
        if path and set_label_image(self.preview_label, path, 640, 420):
            self.preview_label.setStyleSheet(
                "background: #101827; border: 2px solid #1f9d55; border-radius: 8px;"
            )
        else:
            self.preview_label.setText(capture_preview_text(result))

    def _accept_enrollment_capture(self, result):
        self.capture_result.setPlainText(to_pretty_json(result))
        if not result.get("ok"):
            self.enroll_instruction.setText(
                "Capture failed: {}".format(result.get("error", "unknown"))
            )
            return

        finger_id = self.enroll_finger_id or self._active_enroll_finger_id()
        self.enroll_captures = self.enroll_captures_by_finger.setdefault(finger_id, [])
        sample_index = len(self.enroll_captures)
        if sample_index >= 2:
            self.enroll_instruction.setText("Two samples are already accepted. Reset before recapturing.")
            return

        self.enroll_captures.append(result)
        image_path = capture_image_path(result)
        if image_path:
            set_label_image(self.enroll_sample_labels[sample_index], image_path, 260, 260)
        else:
            self.enroll_sample_labels[sample_index].setText("Saved\n(no image path)")

        self.enroll_sample_meta[sample_index].setText(capture_meta_text(result))
        self._merge_registered_enrollment(result.get("registered_enrollment"))
        finger_label = selected_finger_label(finger_id)
        self._update_enroll_queue_view()
        if len(self.enroll_captures) < 2:
            self.enroll_capture_btn.setText("Capture Sample 2")
            self.enroll_instruction.setText(
                "{} sample 1 accepted. Capture sample 2.".format(finger_label)
            )
        else:
            if self._advance_to_next_queued_finger():
                self.enroll_instruction.setText(
                    "{} complete. Next: {}".format(finger_label, selected_finger_label(self.enroll_finger_id))
                )
            else:
                self.enroll_capture_btn.setText("Enrollment Complete")
                self.enroll_capture_btn.setEnabled(False)
                self.enroll_instruction.setText(
                    "All selected fingers complete. Each has 2 accepted captures."
                )

    def _merge_registered_enrollment(self, enrollment):
        if not enrollment:
            return
        enrollment_id = enrollment.get("id")
        self.enrollment_index = [
            item for item in self.enrollment_index if item.get("id") != enrollment_id
        ]
        self.enrollment_index.insert(0, enrollment)
        self._populate_subject_table()
        subject_id = enrollment.get("subject_id")
        if subject_id and (not self.selected_subject_id or self.selected_subject_id == subject_id):
            self._select_subject(subject_id)

    def _set_enrollment_index(self, enrollments):
        self.enrollment_index = sorted(
            enrollments,
            key=lambda item: float(item.get("created_at") or 0.0),
            reverse=True,
        )
        self._populate_subject_table()
        subject_ids = set(str(item.get("subject_id") or "") for item in self.enrollment_index)
        if self.selected_subject_id in subject_ids:
            self._select_subject(self.selected_subject_id)
        elif self.enrollment_index:
            self._select_subject(str(self.enrollment_index[0].get("subject_id") or ""))
        else:
            self.selected_subject_id = ""
            self.selected_subject_label.setText("No enrolled IDs")
            self.sample_table.setRowCount(0)

    def _populate_subject_table(self):
        groups = {}
        for enrollment in self.enrollment_index:
            subject_id = str(enrollment.get("subject_id") or "")
            if not subject_id:
                continue
            group = groups.setdefault(
                subject_id,
                {
                    "subject_id": subject_id,
                    "fingers": set(),
                    "samples": 0,
                    "updated": 0.0,
                },
            )
            group["fingers"].add(str(enrollment.get("finger_id") or ""))
            group["samples"] += 1
            group["updated"] = max(group["updated"], float(enrollment.get("created_at") or 0.0))

        rows = sorted(groups.values(), key=lambda item: item["updated"], reverse=True)
        self.subject_table.setRowCount(len(rows))
        for row_index, group in enumerate(rows):
            subject_item = QTableWidgetItem(group["subject_id"])
            subject_item.setData(Qt.UserRole, group["subject_id"])
            values = [
                subject_item,
                QTableWidgetItem(str(len([item for item in group["fingers"] if item]))),
                QTableWidgetItem(str(group["samples"])),
                QTableWidgetItem(format_timestamp(group["updated"])),
            ]
            for column, item in enumerate(values):
                self.subject_table.setItem(row_index, column, item)
        self.database_count_label.setText("{} IDs".format(len(rows)))

    def _on_subject_row_selected(self, row, _column):
        item = self.subject_table.item(row, 0)
        if item is not None:
            self._select_subject(str(item.data(Qt.UserRole) or item.text()))

    def _select_subject(self, subject_id):
        self.selected_subject_id = subject_id
        samples = [
            item for item in self.enrollment_index if str(item.get("subject_id") or "") == subject_id
        ]
        self.selected_subject_label.setText(
            "ID: {} | {} fingerprint samples".format(subject_id or "-", len(samples))
        )
        self._populate_sample_table(samples)

    def _populate_sample_table(self, samples):
        samples = sorted(
            samples,
            key=lambda item: (str(item.get("finger_id") or ""), -float(item.get("created_at") or 0.0)),
        )
        self.sample_table.setRowCount(len(samples))
        self.sample_table.setColumnWidth(0, 170)
        for row_index, enrollment in enumerate(samples):
            path = str(enrollment.get("sample_path") or "")
            image = QLabel("No image")
            image.setAlignment(Qt.AlignCenter)
            image.setObjectName("dbImageThumb")
            if path:
                set_label_image(image, path, 160, 160)
            self.sample_table.setCellWidget(row_index, 0, image)
            self.sample_table.setRowHeight(row_index, 174)

            metadata = enrollment.get("metadata") or {}
            quality = metadata.get("quality_score")
            values = [
                selected_finger_label(enrollment.get("finger_id")),
                str(enrollment.get("id") or ""),
                str(enrollment.get("capture_mode") or ""),
                "-" if quality is None else str(quality),
                path,
            ]
            for column, value in enumerate(values, start=1):
                self.sample_table.setItem(row_index, column, QTableWidgetItem(value))

    def _show_identification_result(self, result):
        self.identify_last_result = result
        self.identify_result.setPlainText(to_pretty_json(result))
        capture = result.get("capture") or {}
        probe_image = result.get("probe_image") or capture_image_path(capture)
        if probe_image and set_label_image(self.identify_probe_label, probe_image, 220, 180):
            pass
        elif probe_image:
            self.identify_probe_label.setText(probe_image)
        else:
            self.identify_probe_label.setText("No probe captured")

        self._populate_identify_table(result)
        if result.get("error"):
            self.identify_decision_label.setText("Identification failed: {}".format(result.get("error")))
            clear_image_label(self.identify_match_label, "No match")
            return

        rows = result.get("top_k") or []
        if not rows:
            self.identify_decision_label.setText("No enrolled candidate returned")
            clear_image_label(self.identify_match_label, "No match")
            return

        top = rows[0]
        enrollment = top.get("enrollment") or {}
        sample_path = enrollment.get("sample_path")
        if sample_path and set_label_image(self.identify_match_label, sample_path, 180, 180):
            pass
        else:
            clear_image_label(self.identify_match_label, "No image")
        score = float(top.get("score") or 0.0)
        threshold = float(self.identify_threshold.value())
        if score >= threshold:
            self.identify_decision_label.setText(
                "Identified ID {} / {} with score {:.4f}".format(
                    enrollment.get("subject_id") or "-",
                    selected_finger_label(enrollment.get("finger_id")),
                    score,
                )
            )
        else:
            self.identify_decision_label.setText(
                "No confident match. Best ID {} / {} score {:.4f}".format(
                    enrollment.get("subject_id") or "-",
                    selected_finger_label(enrollment.get("finger_id")),
                    score,
                )
            )

    def _show_verification_result(self, result):
        self.verify_result.setPlainText(to_pretty_json(result))
        capture = result.get("capture") or {}
        probe_image = result.get("probe_image") or capture_image_path(capture)
        if probe_image and set_label_image(self.verify_probe_label, probe_image, 180, 180):
            pass
        elif probe_image:
            self.verify_probe_label.setText(probe_image)
        else:
            clear_image_label(self.verify_probe_label, "No probe")

        if result.get("error"):
            self.verify_decision_label.setText("Verification failed: {}".format(result.get("error")))
            clear_image_label(self.verify_match_label, "No match")
            return

        rows = result.get("top_k") or (result.get("match") or {}).get("top_k") or []
        top = rows[0] if rows else {}
        enrollment = top.get("enrollment") or {}
        sample_path = enrollment.get("sample_path")
        if sample_path and set_label_image(self.verify_match_label, sample_path, 180, 180):
            pass
        else:
            clear_image_label(self.verify_match_label, "No image")

        decision = result.get("verify_decision") or {}
        score = float(decision.get("score") or top.get("score") or 0.0)
        threshold = float(decision.get("threshold") or self.verify_threshold.value())
        claimed = decision.get("claimed_subject_id") or self.verify_subject.text().strip()
        matched = decision.get("matched_subject_id") or enrollment.get("subject_id") or "-"
        finger_id = decision.get("finger_id") or enrollment.get("finger_id") or "-"
        outcome = decision.get("decision") or ("match" if score >= threshold and claimed == matched else "non_match")
        if outcome == "match":
            self.verify_decision_label.setText(
                "Verified ID {} / {} with score {:.4f}".format(
                    claimed,
                    selected_finger_label(finger_id),
                    score,
                )
            )
        else:
            self.verify_decision_label.setText(
                "Non-match. Claimed {} / {}, best {} score {:.4f}".format(
                    claimed or "-",
                    selected_finger_label(finger_id),
                    matched,
                    score,
                )
            )

    def _refresh_status_strip(self):
        self.device_label.setText("Device: {}".format(self.state.device_id()))
        self.mode_label.setText("Mode: {}".format(self.state.mode()))
        self.health_label.setText("Health: {}".format(self.state.health_status()))
        self.sensor_label.setText("Sensor: {}".format("ready" if self.state.sensor_ready() else "blocked"))

        model = self._selected_recognition_model_text()
        if self.state.status:
            runtime = self.state.status.get("model_artifacts", {}).get("list", {}).get("runtime")
            torch_version = self.state.status.get("flare_runtime", {}).get("python", {}).get("torch")
            if model == "-":
                model = "{} / torch {}".format(runtime or "-", torch_version or "-")
        self.model_label.setText("Model: {}".format(model))
        self.sync_label.setText("Sync: pending 0")

    def _summary_text(self):
        payload = {
            "device_id": self.state.device_id(),
            "mode": self.state.mode(),
            "health": self.state.health_status(),
            "sensor_ready": self.state.sensor_ready(),
            "last_error": self.state.last_error,
        }
        if self.state.status:
            payload["edge_store"] = self.state.status.get("edge_store")
            payload["model_artifacts"] = self.state.status.get("model_artifacts", {}).get("validation")
            payload["flare_runtime"] = self.state.status.get("flare_runtime", {}).get("python")
        if self.state.sensor_probe:
            payload["sensor_probe"] = {
                "ready_for_capture": self.state.sensor_probe.get("ready_for_capture"),
                "blockers": self.state.sensor_probe.get("blockers"),
                "next_action": self.state.sensor_probe.get("next_action"),
            }
        return to_pretty_json(payload)

    def _set_busy(self, busy):
        for button in [
            self.live_status_btn,
            self.live_probe_btn,
            self.live_preview_btn,
            self.live_capture_btn,
            self.enroll_preview_btn,
            self.enroll_capture_btn,
            self.enroll_reset_btn,
            self.verify_preview_btn,
            self.verify_button,
            self.identify_preview_btn,
            self.identify_button,
            self.database_refresh_btn,
            self.device_status_btn,
            self.device_probe_btn,
        ]:
            button.setEnabled(not busy)
        if not busy and len(self.enroll_captures) >= 2:
            self.enroll_capture_btn.setEnabled(False)

    def closeEvent(self, event):
        self.stop_sensor_preview()
        self.thread_pool.waitForDone(3000)
        super().closeEvent(event)

    def _populate_identify_table(self, result):
        rows = result.get("top_k") or (result.get("match") or {}).get("top_k") or []
        self.identify_table.setRowCount(len(rows))
        threshold = float(self.identify_threshold.value())
        for row_index, row in enumerate(rows):
            enrollment = row.get("enrollment") or {}
            score = float(row.get("score") or 0.0)
            values = [
                str(row_index + 1),
                str(enrollment.get("subject_id", "")),
                selected_finger_label(enrollment.get("finger_id")),
                "{:.6f}".format(score),
                "identified" if row_index == 0 and score >= threshold else "candidate",
            ]
            for column, value in enumerate(values):
                self.identify_table.setItem(row_index, column, QTableWidgetItem(value))
        self.identify_result.setPlainText(to_pretty_json(result))

    def _apply_style(self):
        self.setStyleSheet(
            """
            QWidget {
                font-family: Inter, DejaVu Sans, Arial, sans-serif;
                font-size: 13px;
                color: #18212f;
            }
            QMainWindow, QWidget {
                background: #f4f6f8;
            }
            QFrame#statusStrip, QGroupBox {
                background: #ffffff;
                border: 1px solid #d7dee6;
                border-radius: 8px;
            }
            QLabel#statusPill {
                background: #eef2f5;
                border-radius: 12px;
                padding: 5px 10px;
                font-weight: 600;
            }
            QLabel#eventLabel {
                color: #607084;
                padding: 4px;
            }
            QLabel#previewBox {
                background: #101827;
                color: #dbeafe;
                border-radius: 8px;
                min-height: 360px;
                font-size: 20px;
                font-weight: 700;
            }
            QLabel#sampleTitle {
                font-weight: 700;
                color: #18212f;
                padding: 4px;
            }
            QLabel#sampleSlot {
                background: #101827;
                color: #dbeafe;
                border: 2px solid #334155;
                border-radius: 8px;
                min-width: 260px;
                min-height: 260px;
                font-size: 18px;
                font-weight: 700;
            }
            QLabel#enrollLivePreview {
                background: #101827;
                color: #dbeafe;
                border: 2px solid #334155;
                border-radius: 8px;
                min-height: 260px;
                font-size: 18px;
                font-weight: 700;
            }
            QLabel#verifyPreview, QLabel#identifyPreview {
                background: #101827;
                color: #dbeafe;
                border: 2px solid #334155;
                border-radius: 8px;
                min-height: 360px;
                font-size: 18px;
                font-weight: 700;
            }
            QLabel#verifyProbe, QLabel#verifyMatch, QLabel#identifyProbe, QLabel#identifyMatch, QLabel#dbImageThumb {
                background: #101827;
                color: #dbeafe;
                border: 1px solid #334155;
                border-radius: 6px;
                min-width: 160px;
                min-height: 150px;
                font-weight: 700;
            }
            QLabel#verifyDecision, QLabel#identifyDecision, QLabel#sectionLead {
                color: #18212f;
                font-weight: 700;
                padding: 4px;
            }
            QLabel#sampleMeta {
                color: #475569;
                padding: 4px;
            }
            QGroupBox {
                margin-top: 8px;
                padding: 12px;
                font-weight: 700;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 4px;
            }
            QPushButton {
                background: #ffffff;
                border: 1px solid #c9d3df;
                border-radius: 6px;
                padding: 8px 12px;
            }
            QPushButton:hover {
                border-color: #2563eb;
            }
            QPushButton:disabled {
                color: #94a3b8;
                background: #eef2f5;
            }
            QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTableWidget {
                background: #ffffff;
                border: 1px solid #c9d3df;
                border-radius: 5px;
                padding: 5px;
            }
            QTabWidget::pane {
                border: 1px solid #d7dee6;
                border-radius: 8px;
                background: #ffffff;
            }
            QTabBar::tab {
                padding: 8px 14px;
                border: 1px solid #d7dee6;
                border-bottom: 0;
                background: #eef2f5;
                margin-right: 2px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
            }
            QTabBar::tab:selected {
                background: #ffffff;
                color: #2563eb;
                font-weight: 700;
            }
            """
        )


def to_pretty_json(value):
    return json.dumps(value, indent=2, sort_keys=True)


def format_timestamp(value):
    try:
        numeric = float(value or 0.0)
    except (TypeError, ValueError):
        numeric = 0.0
    if numeric <= 0:
        return "-"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(numeric))


def append_action_log(message):
    try:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        with Path("/tmp/fingerprint-offline-ui-actions.log").open("a") as handle:
            handle.write("[{}] {}\n".format(stamp, message))
    except Exception:
        pass


FINGER_OPTIONS = [
    ("1", "Right thumb"),
    ("2", "Right index"),
    ("3", "Right middle"),
    ("4", "Right ring"),
    ("5", "Right little"),
    ("6", "Left thumb"),
    ("7", "Left index"),
    ("8", "Left middle"),
    ("9", "Left ring"),
    ("10", "Left little"),
]


def selected_finger_label(finger_id):
    for item_id, label in FINGER_OPTIONS:
        if str(item_id) == str(finger_id):
            return "{} - {}".format(item_id, label)
    return "Finger {}".format(finger_id or "-")


def default_probe_image():
    return os.environ.get(
        "FINGERPRINT_EDGE_PROBE_IMAGE",
        "~/fingerprint-edge-fixtures/00002313_L_500_plain_10.png",
    )


def capture_preview_text(result):
    if not result:
        return "No capture"
    if result.get("ok") or result.get("success"):
        saved = result.get("saved_image", {}).get("path") or result.get("raw_object_uri") or "saved"
        return "Captured\n{}".format(saved)
    return "Capture failed\n{}".format(result.get("error", "unknown"))


def capture_image_path(result):
    if not result:
        return ""
    saved = result.get("saved_image") or {}
    debug = result.get("debug_preview_image") or {}
    return saved.get("path") or debug.get("path") or ""


def capture_meta_text(result):
    quality = result.get("quality_score")
    nfiq2 = result.get("nfiq2_score")
    is_spoof = result.get("is_spoof")
    if is_spoof is True:
        pad = "spoof"
    elif is_spoof is False:
        pad = "live"
    else:
        pad = "n/a"
    return "quality: {} | nfiq2: {} | PAD: {}".format(
        "-" if quality is None else quality,
        "-" if nfiq2 is None else nfiq2,
        pad,
    )


def set_label_image(label, image_path, width, height):
    pixmap = load_capture_pixmap(image_path)
    if pixmap is None or pixmap.isNull():
        return False
    scaled = pixmap.scaled(
        width,
        height,
        Qt.KeepAspectRatio,
        Qt.SmoothTransformation,
    )
    if scaled.isNull():
        return False
    label.clear()
    label.setPixmap(scaled)
    return True


def clear_image_label(label, text):
    label.clear()
    label.setText(text)


def load_capture_pixmap(image_path):
    try:
        path = Path(image_path).expanduser()
        if not path.is_file():
            return None
        if path.suffix.lower() == ".pgm":
            image = load_pgm_image(path)
            return QPixmap.fromImage(image) if image is not None else None
        pixmap = QPixmap(str(path))
        return pixmap if not pixmap.isNull() else None
    except Exception:
        return None


def load_pgm_image(path):
    width, height, pixels = read_p5_pgm(path)
    image = QImage(pixels, width, height, width, QImage.Format_Grayscale8)
    if image.isNull():
        return None
    return image.copy()


def read_p5_pgm(path):
    data = Path(path).read_bytes()
    index = 0

    def read_token():
        nonlocal index
        while index < len(data):
            if data[index] in b" \t\r\n":
                index += 1
                continue
            if data[index] == 35:
                while index < len(data) and data[index] not in b"\r\n":
                    index += 1
                continue
            break
        start = index
        while index < len(data) and data[index] not in b" \t\r\n":
            index += 1
        if start == index:
            raise ValueError("missing PGM token")
        return data[start:index].decode("ascii")

    magic = read_token()
    if magic != "P5":
        raise ValueError("unsupported PGM magic: {}".format(magic))
    width = int(read_token())
    height = int(read_token())
    maxval = int(read_token())
    if maxval > 255:
        raise ValueError("16-bit PGM is not supported")
    if index < len(data) and data[index] in b" \t\r\n":
        index += 1
    pixels = data[index:]
    expected = width * height
    if len(pixels) != expected:
        raise ValueError("expected {} PGM pixels, got {}".format(expected, len(pixels)))
    return width, height, pixels
