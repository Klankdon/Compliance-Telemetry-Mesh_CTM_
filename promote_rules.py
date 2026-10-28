# promote_rules.py concept
import json
import shutil
import os

def promote_staging_rules():
    training_file = "training.json"
    live_file = "hrt.json"
    backup_file = "hrt.json.bak"

    if not os.path.exists(training_file):
        return {"status": "error", "message": "No training.json found to promote."}

    # 1. Validate Schema Integrity
    try:
        with open(training_file, "r") as f:
            data = json.load(f)
            # Ensure essential keys exist
            required_keys = ["facility_shorthand", "human_speech_phrases", "model_signatures"]
            if not all(k in data for k in required_keys):
                raise ValueError("Missing required schema keys in training.json")
    except Exception as e:
        return {"status": "error", "message": f"Validation failed: {str(e)}"}

    # 2. Atomic Swap with Rollback Safety
    try:
        if os.path.exists(live_file):
            shutil.copyfile(live_file, backup_file)
        shutil.move(training_file, live_file)
        return {"status": "success", "message": "Successfully promoted training.json to hrt.json."}
    except Exception as e:
        if os.path.exists(backup_file):
            shutil.copyfile(backup_file, live_file)
        return {"status": "error", "message": f"Promotion failed, restored backup: {str(e)}"}
