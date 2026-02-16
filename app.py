# app.py

import sys
from PyQt6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QTextEdit,
    QFileDialog,
    QLabel,
    QFrame,
)
from PyQt6.QtGui import QFont, QColor, QPalette
from PyQt6.QtCore import Qt

from claim_engine import run_full_pipeline


class ClaimValidatorApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ClaimValidator™ – CMS-1500 Quality Engine")
        self.setMinimumSize(1000, 700)

        self.pdf_path = None

        # -------------------------
        # Main layout
        # -------------------------
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)

        # -------------------------
        # Header bar
        # -------------------------
        header = QLabel("   ClaimValidator™")
        header.setStyleSheet("""
            background-color: #2B547E;
            color: white;
            font-size: 22px;
            font-weight: bold;
            padding: 12px;
        """)
        header.setFixedHeight(55)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        main_layout.addWidget(header)

        # -------------------------
        # Body layout (sidebar + content)
        # -------------------------
        body_layout = QHBoxLayout()

        # -------------------------
        # Sidebar
        # -------------------------
        sidebar = QFrame()
        sidebar.setFixedWidth(220)
        sidebar.setStyleSheet("""
            background-color: #F0F4F7;
            border-right: 1px solid #C0C0C0;
        """)

        sidebar_layout = QVBoxLayout()
        sidebar_layout.setContentsMargins(15, 15, 15, 15)
        sidebar_layout.setSpacing(20)

        self.info_label = QLabel("Select a CMS-1500 PDF")
        self.info_label.setWordWrap(True)
        self.info_label.setStyleSheet("font-size: 14px;")
        sidebar_layout.addWidget(self.info_label)

        self.select_button = QPushButton("Select PDF")
        self.select_button.setStyleSheet(self.button_style())
        self.select_button.clicked.connect(self.select_pdf)
        sidebar_layout.addWidget(self.select_button)

        self.run_button = QPushButton("Run Validation")
        self.run_button.setStyleSheet(self.button_style())
        self.run_button.clicked.connect(self.run_validation)
        self.run_button.setEnabled(False)
        sidebar_layout.addWidget(self.run_button)

        sidebar_layout.addStretch()
        sidebar.setLayout(sidebar_layout)

        # -------------------------
        # Output panel
        # -------------------------
        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setStyleSheet("""
            QTextEdit {
                background-color: #FFFFFF;
                border: none;
                padding: 15px;
                font-size: 14px;
                font-family: Consolas, monospace;
            }
        """)

        body_layout.addWidget(sidebar)
        body_layout.addWidget(self.output)

        main_layout.addLayout(body_layout)
        self.setLayout(main_layout)

    # -------------------------
    # Button styling
    # -------------------------
    def button_style(self):
        return """
            QPushButton {
                background-color: #2B547E;
                color: white;
                padding: 10px;
                border-radius: 6px;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #3A6EA5;
            }
            QPushButton:disabled {
                background-color: #A0A0A0;
            }
        """

    # -------------------------
    # File selection
    # -------------------------
    def select_pdf(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select CMS-1500 PDF",
            "",
            "PDF Files (*.pdf);;All Files (*)",
        )
        if file_path:
            self.pdf_path = file_path
            self.info_label.setText(f"Selected:\n{file_path}")
            self.run_button.setEnabled(True)
            self.output.clear()

    # -------------------------
    # Run validation
    # -------------------------
    def run_validation(self):
        if not self.pdf_path:
            return

        self.output.clear()
        self.output.append("Running extraction and validation...\n")

        try:
            data, validation = run_full_pipeline(self.pdf_path)

            self.output.append("=== SUMMARY ===\n")
            self.output.append(f"Patient Name: {data.get('patient_name', 'N/A')}")
            self.output.append(f"Policy #: {data.get('insured_policy_number', 'N/A')}\n")

            service_lines = data.get("service_lines", [])
            self.output.append(f"Service lines: {len(service_lines)}")
            for i, sl in enumerate(service_lines, start=1):
                self.output.append(
                    f"  Line {i}: CPT {sl['cpt']}, POS {sl['pos']}, "
                    f"Charge {sl['charge']}, Units {sl['units']}, NPI {sl['rendering_npi']}"
                )
            self.output.append("")

            self.output.append("=== VALIDATION ===")
            if validation["errors"]:
                self.output.append("\nErrors:")
                for e in validation["errors"]:
                    self.output.append(f"  - {e}")
            else:
                self.output.append("\nNo errors.")

            if validation["warnings"]:
                self.output.append("\nWarnings:")
                for w in validation["warnings"]:
                    self.output.append(f"  - {w}")

            self.output.append("\nDone.")

        except Exception as e:
            self.output.append("\n❌ An error occurred:")
            self.output.append(str(e))


def main():
    app = QApplication(sys.argv)
    window = ClaimValidatorApp()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()