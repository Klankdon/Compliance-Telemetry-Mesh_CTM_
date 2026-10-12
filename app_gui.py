import sys
import PyQt6.sip  # Forces PyInstaller to bundle the C++ bindings
import requests
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, 
    QLabel, QTextEdit, QLineEdit, QPushButton, QMessageBox
)

# Set to HP EliteDesk's static Tailscale IP
API_ENDPOINT = "http://192.168.23.8:8000/api/audit"

class AuditClientApp(QWidget):
    def __init__(self):
        super().__init__()
        self.initUI()

    def initUI(self):
        self.setWindowTitle("BVI Clinical Documentation Compliance Auditor")
        self.resize(750, 650)
        layout = QVBoxLayout()

        # Input fields
        h_layout = QHBoxLayout()
        self.patient_in = QLineEdit()
        self.patient_in.setPlaceholderText("Patient Hash ID")
        self.provider_in = QLineEdit()
        self.provider_in.setPlaceholderText("Provider ID")
        h_layout.addWidget(QLabel("Patient:"))
        h_layout.addWidget(self.patient_in)
        h_layout.addWidget(QLabel("Provider:"))
        h_layout.addWidget(self.provider_in)
        layout.addLayout(h_layout)

        # Document Text Area
        layout.addWidget(QLabel("Clinical Note Content:"))
        self.text_in = QTextEdit()
        layout.addWidget(self.text_in)

        # Audit Action Button
        self.btn = QPushButton("Run Compliance Audit")
        self.btn.clicked.connect(self.submit_audit)
        layout.addWidget(self.btn)

        # Output Results Scorecard
        self.result_label = QLabel("Status: Ready")
        self.result_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        layout.addWidget(self.result_label)

        self.source_label = QLabel("Suspected Engine: N/A")
        self.source_label.setStyleSheet("font-size: 13px; color: #555;")
        layout.addWidget(self.source_label)

        layout.addWidget(QLabel("Forensic Indicators & Reasoning:"))
        self.reasons_out = QTextEdit()
        self.reasons_out.setReadOnly(True)
        layout.addWidget(self.reasons_out)

        self.setLayout(layout)

    def submit_audit(self):
        patient_id = self.patient_in.text().strip()
        provider_id = self.provider_in.text().strip()
        note_text = self.text_in.toPlainText().strip()

        if not note_text:
            QMessageBox.warning(self, "Error", "Note content cannot be empty.")
            return

        self.btn.setEnabled(False)
        self.result_label.setText("Status: Analyzing style and linguistic markers...")
        QApplication.processEvents()

        try:
            res = requests.post(
                API_ENDPOINT,
                json={"patient_id": patient_id, "provider_id": provider_id, "note_text": note_text},
                timeout=30
            )
            data = res.json()
            
            # Unpack expanded LLM attribution fields
            is_ai = data.get("is_ai", False)
            probability = data.get("ai_probability", 0.0)
            suspected_source = data.get("suspected_source", "Unknown / Human")
            reasons = data.get("reasons", [])

            if is_ai or probability > 50.0:
                self.result_label.setText(f"FLAGGED: AI-Generated Content Detected ({probability:.1f}%)")
                self.result_label.setStyleSheet("color: red; font-weight: bold; font-size: 14px;")
            else:
                self.result_label.setText(f"PASSED: Human-Authored Likelihood High ({100.0 - probability:.1f}%)")
                self.result_label.setStyleSheet("color: green; font-weight: bold; font-size: 14px;")

            self.source_label.setText(f"Suspected Authoring Engine: <b>{suspected_source}</b>")
            self.reasons_out.setText("\n".join(f"• {r}" for r in reasons))

        except Exception as e:
            QMessageBox.critical(self, "Connection Error", f"Unable to reach audit engine over Tailscale:\n{str(e)}")
            self.result_label.setText("Status: Connection Failed")
        
        self.btn.setEnabled(True)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = AuditClientApp()
    window.show()
    sys.exit(app.exec())
