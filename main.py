import json
import requests
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI()

class AuditRequest(BaseModel):
    document_text: str

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "llama3.2:3b"  # Or an 8b model depending on RAM capacity

@app.post("/audit")
def analyze_clinical_document(req: AuditRequest):
    system_prompt = (
        "You are an expert forensic linguist and AI-text attribution engine. "
        "Analyze the provided clinical text. Determine if it is human-authored or AI-generated. "
        "Return a strict JSON response with the following keys: "
        "'is_ai' (boolean), "
        "'ai_probability' (float between 0.0 and 100.0), "
        "'suspected_source' (string: 'OpenAI', 'Anthropic Claude', 'Google Gemini', 'Microsoft Copilot', or 'Human/Unknown'), "
        "'reasoning' (short string explaining lexical or structural markers)."
    )
    
    payload = {
        "model": MODEL_NAME,
        "prompt": f"{system_prompts}\n\nText to analyze:\n{req.document_text}",
        "format": "json",
        "stream": False
    }
    
    response = requests.post(OLLAMA_URL, json=payload)
    if response.status_code != 200:
        raise HTTPException(status_code=500, status_code_detail="LLM inference failed")
    
    result = response.json().get("response", "{}")
    try:
        parsed_result = json.loads(result)
    except json.JSONDecodeError:
        parsed_result = {"error": "Failed to parse model JSON output", "raw": result}
        
    return parsed_result
