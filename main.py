import json
import re
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import requests

app = FastAPI(title="BVI Clinical AI Document Analyzer")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

OLLAMA_URL = "http://127.0.0.1:11434/api/generate"

# Core deterministic markers common in raw AI medical outputs
CLINICAL_AI_PATTERNS = [
    r"as an ai language model",
    r"it is important to note that",
    r"delve into",
    r"in summary",
    r"furthermore, it is essential",
    r"patient exhibits typical symptoms of",
    r"comprehensive assessment reveals",
]


class AuditRequest(BaseModel):
  patient_id: str
  provider_id: str
  note_text: str


def run_heuristic_check(text: str):
  score = 0.0
  reasons = []

  for pattern in CLINICAL_AI_PATTERNS:
    if re.search(pattern, text, re.IGNORECASE):
      score += 0.20
      reasons.append(f"Boilerplate phrase detected: '{pattern}'")

  return min(score, 1.0), reasons


@app.post("/api/audit")
def audit_document(req: AuditRequest):
  if not req.note_text.strip():
    raise HTTPException(status_code=400, detail="Empty note content")

  # Step 1: Fast Heuristics
  heuristic_score, reasons = run_heuristic_check(req.note_text)

  # Step 2: Ollama SLM Analysis (Keep context short for M92p CPU execution)
  prompt = f"""[INST] Analyze the clinical text below for unedited AI-generated content or synthetic medical hallucinations.
Return ONLY valid JSON: {{"score": <0.0-1.0>, "flags": [<string>]}}

Text:
{req.note_text[:2000]} [/INST]"""

  try:
    res = requests.post(
        OLLAMA_URL,
        json={
            "model": "llama3.2:1b",
            "prompt": prompt,
            "format": "json",
            "stream": False,
            "options": {
                "num_ctx": 2048,  # Constrain context to conserve RAM
                "temperature": 0.1,
            },
        },
        timeout=15,
    )
    slm_data = res.json().get("response", "{}")
    parsed = json.loads(slm_data)
  except Exception as e:
    parsed = {"score": 0.0, "flags": [f"SLM pass bypassed/failed: {str(e)}"]}

  final_score = max(heuristic_score, float(parsed.get("score", 0.0)))
  all_reasons = reasons + parsed.get("flags", [])

  return {
      "patient_id": req.patient_id,
      "provider_id": req.provider_id,
      "risk_score": round(final_score, 2),
      "compliance_flag": final_score >= 0.40,
      "reasons": all_reasons,
  }
