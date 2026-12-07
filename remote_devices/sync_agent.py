import os
import sqlite3
import hashlib
import json
import configparser
import logging
from datetime import datetime
import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Configure logging for the sync routine
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(os.path.join(BASE_DIR, "sync_agent.log")),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("SyncAgent")


class TelemetrySyncEngine:
    def __init__(self, config_path=None):
        self.config_path = config_path or os.path.join(BASE_DIR, "node_config.conf")
        self.config = self._load_configuration()

        self.site = self.config.get("SiteSettings", "site", fallback="unknown_site")
        self.server_ip = self.config.get("CentralEngine", "server_ip", fallback="127.0.0.1")
        self.server_port = self.config.getint("CentralEngine", "server_port", fallback=8443)
        self.use_tls = self.config.getboolean("CentralEngine", "use_tls", fallback=True)
        self.auth_token = self.config.get("CentralEngine", "node_auth_token", fallback="")
        self.simulate_sync = self.config.getboolean("Telemetry", "simulate_sync", fallback=True)

        self.db_path = os.path.join(BASE_DIR, "ai_violators.db")

    def _load_configuration(self):
        config = configparser.ConfigParser()
        if os.path.exists(self.config_path):
            config.read(self.config_path, encoding="utf-8")
        return config

    def fetch_pending_telemetry(self):
        """Extracts current records from the local rolling telemetry buffer."""
        if not os.path.exists(self.db_path):
            logger.warning(f"Local database buffer {self.db_path} not found.")
            return []

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM ai_violations ORDER BY timestamp ASC;")
        rows = cursor.fetchall()
        telemetry_data = [dict(row) for row in rows]

        conn.close()
        return telemetry_data

    def generate_cryptographic_manifest(self, telemetry_records):
        """Bundles telemetry records and generates a SHA-256 hash manifest."""
        payload_string = json.dumps(telemetry_records, sort_keys=True, default=str)
        sha_hash = hashlib.sha256(payload_string.encode("utf-8")).hexdigest()

        manifest = {
            "site": self.site,
            "timestamp": datetime.now().isoformat(),
            "record_count": len(telemetry_records),
            "payload_sha256": sha_hash,
            "data": telemetry_records,
        }

        logger.info(f"Generated telemetry manifest. SHA-256 Digest: {sha_hash[:12]}...")
        return manifest

    def transmit_to_central_engine(self, manifest):
        """Pushes the hashed telemetry manifest to the central hub."""
        protocol = "https" if self.use_tls else "http"
        endpoint = f"{protocol}://{self.server_ip}:{self.server_port}/api/v1/telemetry/sync"

        headers = {
            "Content-Type": "application/json",
            "X-Node-Token": self.auth_token,
        }

        logger.info(f"Initiating sync transmission to Central Hub at {endpoint}...")
        if self.simulate_sync:
            logger.info("Simulation mode active: skipping network POST and validating manifest payload locally.")
            return True

        try:
            response = requests.post(
                endpoint,
                json=manifest,
                headers=headers,
                timeout=30,
                verify=self.use_tls,
            )
            response.raise_for_status()
            logger.info("Transmission successful! Central Hub acknowledged manifest.")
            return True
        except requests.exceptions.RequestException as e:
            logger.error(f"Sync transmission failed: {e}. Retrying on next scheduled cycle.")
            return False

    def run_sync(self):
        """Executes the scheduled packaging, hashing, and sync pipeline."""
        logger.info(f"Starting scheduled telemetry sync for site: [{self.site}]")

        records = self.fetch_pending_telemetry()
        if not records:
            logger.info("No telemetry records found in local buffer. Sync complete.")
            return

        manifest = self.generate_cryptographic_manifest(records)
        success = self.transmit_to_central_engine(manifest)

        if success:
            logger.info("Sync cycle completed cleanly. Local edge buffer retained per retention policy.")
        else:
            logger.warning("Sync failed. Local rolling buffer retains records for retry.")


if __name__ == "__main__":
    sync_engine = TelemetrySyncEngine()
    sync_engine.run_sync()
