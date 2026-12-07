import os
import json
import shutil

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

LEGACY_KEYS = ["facility_shorthand", "human_speech_phrases", "model_signatures"]
GENERAL_KEYS = ["baseline_patterns", "expected_phrases", "indicator_groups"]


def _has_valid_schema(data: dict) -> bool:
    if not isinstance(data, dict):
        return False
    return all(k in data for k in GENERAL_KEYS) or all(k in data for k in LEGACY_KEYS)


def promote_staging_rules(
    staging_file: str | None = None,
    live_file: str | None = None,
    backup_file: str | None = None,
):
    staging_path = staging_file or os.getenv("CTM_STAGING_RULES_FILE", "training.json")
    live_path = live_file or os.getenv("CTM_BASELINE_FILE", "hrt.json")
    backup_path = backup_file or os.getenv("CTM_RULES_BACKUP_FILE", f"{live_path}.bak")

    if not os.path.exists(staging_path):
        return {"status": "error", "message": f"No staging rules file found at {staging_path}."}

    # 1. Validate Schema Integrity
    try:
        with open(staging_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not _has_valid_schema(data):
            raise ValueError("Missing required baseline/signature keys in staging rules file.")
    except Exception as e:
        return {"status": "error", "message": f"Validation failed: {str(e)}"}

    # 2. Backup & Swap with Rollback Safety
    had_live = os.path.exists(live_path)
    try:
        if had_live:
            shutil.copyfile(live_path, backup_path)
        shutil.move(staging_path, live_path)
        return {
            "status": "success",
            "message": f"Successfully promoted {staging_path} to {live_path}.",
        }
    except Exception as e:
        if had_live and os.path.exists(backup_path):
            try:
                shutil.copyfile(backup_path, live_path)
            except Exception as restore_err:
                return {
                    "status": "error",
                    "message": f"Promotion failed ({e}) and rollback also failed: {restore_err}",
                }
        return {
            "status": "error",
            "message": f"Promotion failed, restored backup if available: {str(e)}",
        }
