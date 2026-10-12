import requests
import tkinter as tk
from tkinter import messagebox, font

# Set to HP EliteDesk's static Tailscale IP
API_ENDPOINT = "http://192.168.23.8:8000/api/audit"

def submit_audit():
    patient_id = patient_in.get().strip()
    provider_id = provider_in.get().strip()
    note_text = text_in.get("1.0", tk.END).strip()

    if not note_text:
        messagebox.showwarning("Error", "Note content cannot be empty.")
        return

    btn.config(state=tk.DISABLED)
    result_label.config(text="Status: Analyzing style and linguistic markers...", fg="black")
    app.update()

    try:
        res = requests.post(
            API_ENDPOINT,
            json={"patient_id": patient_id, "provider_id": provider_id, "note_text": note_text},
            timeout=30
        )
        data = res.json()
        
        is_ai = data.get("is_ai", False)
        probability = data.get("ai_probability", 0.0)
        suspected_source = data.get("suspected_source", "Unknown / Human")
        reasons = data.get("reasons", [])

        if is_ai or probability > 50.0:
            result_label.config(text=f"FLAGGED: AI-Generated Content Detected ({probability:.1f}%)", fg="red")
        else:
            result_label.config(text=f"PASSED: Human-Authored Likelihood High ({100.0 - probability:.1f}%)", fg="green")

        source_label.config(text=f"Suspected Authoring Engine: {suspected_source}")
        
        reasons_out.config(state=tk.NORMAL)
        reasons_out.delete("1.0", tk.END)
        reasons_out.insert(tk.END, "\n".join(f"• {r}" for r in reasons))
        reasons_out.config(state=tk.DISABLED)

    except Exception as e:
        messagebox.showerror("Connection Error", f"Unable to reach audit engine over Tailscale:\n{str(e)}")
        result_label.config(text="Status: Connection Failed", fg="red")
    
    btn.config(state=tk.NORMAL)

# Main Application Setup
app = tk.Tk()
app.title("BVI Clinical Documentation Compliance Auditor")
app.geometry("750x650")
app.configure(padx=20, pady=20)

bold_font = font.Font(weight="bold", size=10)
status_font = font.Font(weight="bold", size=12)

# Input Fields Row
input_frame = tk.Frame(app)
input_frame.pack(fill=tk.X, pady=(0, 10))

tk.Label(input_frame, text="Patient:").pack(side=tk.LEFT)
patient_in = tk.Entry(input_frame, width=20)
patient_in.pack(side=tk.LEFT, padx=(5, 20))

tk.Label(input_frame, text="Provider:").pack(side=tk.LEFT)
provider_in = tk.Entry(input_frame, width=20)
provider_in.pack(side=tk.LEFT, padx=(5, 0))

# Document Text Area
tk.Label(app, text="Clinical Note Content:", font=bold_font).pack(anchor=tk.W, pady=(10, 5))
text_in = tk.Text(app, height=12, wrap=tk.WORD)
text_in.pack(fill=tk.BOTH, expand=True)

# Audit Action Button
btn = tk.Button(app, text="Run Compliance Audit", font=bold_font, bg="#e0e0e0", command=submit_audit)
btn.pack(fill=tk.X, pady=15, ipady=5)

# Output Results Scorecard
result_label = tk.Label(app, text="Status: Ready", font=status_font)
result_label.pack(anchor=tk.W)

source_label = tk.Label(app, text="Suspected Engine: N/A", fg="#555555")
source_label.pack(anchor=tk.W, pady=(0, 10))

tk.Label(app, text="Forensic Indicators & Reasoning:", font=bold_font).pack(anchor=tk.W, pady=(10, 5))
reasons_out = tk.Text(app, height=6, wrap=tk.WORD, state=tk.DISABLED, bg="#f5f5f5")
reasons_out.pack(fill=tk.BOTH, expand=True)

app.mainloop()
