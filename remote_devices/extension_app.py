import os
import time
import sqlite3
import configparser
import logging
from datetime import datetime, timedelta

# Configure logging for the edge node telemetry service
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler("extension_agent.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("ExtensionAgent")

class RemoteEdgeNode:
    def __init__(self, config_path="node_config.conf"):
        self.config_path = config_path
        self.config = self._load_configuration()
        
        # Parse settings from config
        self.site = self.config.get("SiteSettings", "site", fallback="unknown_site")
        self.subnet = self.config.get("SiteSettings", "subnet", fallback="10.0.0.0/16")
        self.domain_controller = self.config.get("SiteSettings", "domain_controller", fallback="dc01.org.local")
        
        # Local SQLite buffer path for the 96-hour sliding window
        self.db_path = "edge_telemetry_buffer.db"
        self._initialize_local_db()

    def _load_configuration(self):
        """Loads or creates a default node configuration file."""
        config = configparser.ConfigParser()
        if not os.path.exists(self.config_path):
            logger.warning(f"Config file {self.config_path} not found. Generating default template.")
            config["SiteSettings"] = {
                "site": "clinic_main",
                "subnet": "192.168.1.0/24",
                "domain_controller": "DC-MAIN01.org.local",
                "intune_connector": "yes"
            }
            config["SecurityAndAccess"] = {
                "ssh": "yes",
                "web_gui": "no",
                "web_gui_port": "59056"
            }
            config["Telemetry"] = {
                "buffer_retention_hours": "96",
                "sync_cron": "23:00"
            }
            with open(self.config_path, "w") as configfile:
                config.write(configfile)
        else:
            config.read(self.config_path)
        return config

    def _initialize_local_db(self):
        """Initializes the local SQLite buffer enforcing the 96-hour retention policy."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Dynamic table creation matching our ai_violations specification
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ai_violations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                device_id TEXT NOT NULL,
                device_name TEXT,
                site_location TEXT,
                attempted_target TEXT NOT NULL,
                http_status_code INTEGER DEFAULT 403,
                attempt_count_24h INTEGER DEFAULT 1,
                metadata TEXT
            );
        """)
        conn.commit()
        conn.close()
        logger.info(f"Local edge telemetry buffer initialized at {self.db_path}")

    def purge_expired_records(self):
        """Enforces the 96-hour rolling window by scrubbing records older than 4 days."""
        retention_hours = self.config.getint("Telemetry", "buffer_retention_hours", fallback=96)
        cutoff_time = datetime.now() - timedelta(hours=retention_hours)
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM ai_violations WHERE timestamp < ?", (cutoff_time.strftime('%Y-%m-%d %H:%M:%S'),))
        deleted_count = cursor.rowcount
        conn.commit()
        conn.close()
        
        if deleted_count > 0:
            logger.info(f"Purged {deleted_count} expired telemetry record(s) older than {retention_hours} hours.")

    def log_violation(self, device_id, device_name, attempted_target, metadata=None):
        """Logs an intercepted AI bypass or GPO block event into the local rolling buffer."""
        self.purge_expired_records()
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Check if an entry for this device and target already exists within the last 24h to aggregate count
        cursor.execute("""
            SELECT id, attempt_count_24h FROM ai_violations 
            WHERE device_id = ? AND attempted_target = ? 
            AND
