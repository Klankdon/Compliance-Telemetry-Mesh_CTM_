import os
import requests
import tkinter as tk
from tkinter import messagebox, font

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Audit API Endpoint (configure via CTM_API_ENDPOINT in environment or .env)
API_ENDPOINT = os.getenv("CTM_API_ENDPOINT", "http://127.0.0.1:8000/api/audit")


def submit_audit():
    subject_id = subject_in.get().strip()
    actor_id = actor_in.get().strip()
    doc_type = doc_type_in.get().strip()
    content_text = text_in.get("1.0", tk.END).strip()

    if not content_text:
        messagebox.showwarning("Error", "Content cannot be empty.")
        return

    btn.config(state=tk.DISABLED)
    result_label.config(text="Status: Calculating token perplexity & sentence burstiness...", fg="black")
    app.update()

    try:
        res = requests.post(
            API_ENDPOINT,
            json={
                "subject_id": subject_id,
                "actor_id": actor_id,
                "doc_type": doc_type,
                "content_text": content_text,
            },
            timeout=30,
        )

        if res.status_code != 200:
            messagebox.showerror("Engine Error", f"Server returned status {res.status_code}:\n{res.text}")
            result_label.config(text="Status: Audit Failed (Engine Error)", fg="#d9534f")
            btn.config(state=tk.NORMAL)
            return

        data = res.json()

        probability = float(data.get("ai_probability", 0.0))
        suspected_source = data.get("suspected_source", "Unknown / Human")
        reasons = data.get("reasons", [])
        metrics = data.get("metrics", {})

        # Color & Threshold Tiers
        # > 60%: Red (Likely AI)
        # 46 - 60%: Amber / Orange (Mixed / Polished AI)
        # 0 - 45%: Green (Human Authored)
        if probability > 60.0:
            result_label.config(
                text=f"FLAGGED: AI-Generated Content Detected ({probability:.1f}%)",
                fg="#d9534f",  # Red
            )
        elif probability >= 46.0:
            result_label.config(
                text=f"REVIEW: Mixed / Polished AI ({probability:.1f}%)",
                fg="#d97706",  # Amber / Warm Yellow-Orange
            )
        else:
            result_label.config(
                text=f"PASSED: Human Authored ({probability:.1f}%)",
                fg="#2e7d32",  # Green
            )

        source_label.config(text=f"Suspected Authoring Engine: {suspected_source}")

        # Format output string including Document Type and Metrics
        reasons_out.config(state=tk.NORMAL)
        reasons_out.delete("1.0", tk.END)

        output_text = ""
        if doc_type:
            output_text += f"Document Type: {doc_type}\n\n"

        output_text += "\n".join(f"• {r}" for r in reasons)
        if metrics:
            output_text += "\n\n--- Statistical Metrics ---\n"
            output_text += f"• Raw Perplexity: {data.get('perplexity', 'N/A')}\n"
            output_text += f"• Sentence Burstiness: {metrics.get('burstiness', 'N/A')}\n"
            output_text += f"• Entropy Score: {metrics.get('entropy', 'N/A')}"

        reasons_out.insert(tk.END, output_text)
        reasons_out.config(state=tk.DISABLED)

    except Exception as e:
        messagebox.showerror("Connection Error", f"Unable to reach audit engine:\n{str(e)}")
        result_label.config(text="Status: Connection Failed", fg="#d9534f")

    btn.config(state=tk.NORMAL)


# Main Application Setup
app = tk.Tk()
app.title("CTM Documentation & Telemetry Auditor")
app.geometry("800x700")
app.configure(padx=20, pady=20)

bold_font = font.Font(weight="bold", size=10)
status_font = font.Font(weight="bold", size=12)

# Top Input Fields Frame (Subject, Actor, Doc Type)
input_frame = tk.Frame(app)
input_frame.pack(fill=tk.X, pady=(0, 10))

tk.Label(input_frame, text="Subject:").pack(side=tk.LEFT)
subject_in = tk.Entry(input_frame, width=15)
subject_in.pack(side=tk.LEFT, padx=(5, 15))

tk.Label(input_frame, text="Actor:").pack(side=tk.LEFT)
actor_in = tk.Entry(input_frame, width=15)
actor_in.pack(side=tk.LEFT, padx=(5, 15))

tk.Label(input_frame, text="Doc Type:").pack(side=tk.LEFT)
doc_type_in = tk.Entry(input_frame, width=20)
doc_type_in.pack(side=tk.LEFT, padx=(5, 0))

# Document Text Area
tk.Label(app, text="Content to Audit:", font=bold_font).pack(anchor=tk.W, pady=(10, 5))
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

tk.Label(app, text="Forensic Indicators & Metrics:", font=bold_font).pack(anchor=tk.W, pady=(10, 5))
reasons_out = tk.Text(app, height=8, wrap=tk.WORD, state=tk.DISABLED, bg="#f5f5f5")
reasons_out.pack(fill=tk.BOTH, expand=True)

app.mainloop()
