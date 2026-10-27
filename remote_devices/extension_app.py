import os
import time
import sqlite3
import configparser
import logging
import importlib
import glob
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
        
        # Parse site and central server settings from config
        self.site = self.config.get("SiteSettings", "site", fallback="unknown_site")
        self.subnet = self.config.get("SiteSettings", "subnet", fallback="10.0.0.0/16")
        self.domain_controller = self.config.get("SiteSettings", "domain_controller", fallback="dc01.org.local")
        
        # Central Perplexity Engine Routing
        self.server_ip = self.config.get("CentralEngine", "server_ip", fallback="127.0.0.1")
        self.server_port = self.config.getint("CentralEngine", "server_port", fallback=8443)
        self.use_tls = self.config.getboolean("CentralEngine", "use_tls", fallback=True)
        self.auth_token = self.config.get("CentralEngine", "node_auth_token", fallback="")
        
        # Local SQLite buffer path for the 96-hour sliding window
        self.db_path = "ai_violators.db"
        self._initialize_local_db()

    def load_plugins(self):
        """Dynamically discovers and loads all security plugins from the plugins/ directory."""
        self.plugins = []
        plugin_files = glob.glob("plugins/*.py")
        
        for file_path in plugin_files:
            module_name = os.path.basename(file_path)[:-3]
            if module_name.startswith("__"):
                continue
            try:
                # Dynamic import
                spec = importlib.util.spec_from_file_location(module_name, file_path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                
                # Look for classes inheriting from EdgeSecurityPlugin
                for item_name in dir(mod):
                    item = getattr(mod, item_name)
                    if isinstance(item, type) and issubclass(item, EdgeSecurityPlugin) and item is not EdgeSecurityPlugin:
                        plugin_instance = item(self)
                        plugin_instance.setup()
                        self.plugins.append(plugin_instance)
                        logger.info(f"Loaded extension plugin: [{item_name}]")
            except Exception as e:
                logger.error(f"Failed to load plugin from {file_path}: {e}")

    def run_agent_loop(self):
        """Updated daemon execution loop with dynamic plugin polling."""
        logger.info(f"Remote Edge Agent started for site: [{self.site}]")
        self.load_plugins()
        
        logger.info("Edge agent daemon running with active plugins. Press Ctrl+C to exit.")
        try:
            while True:
                # Poll all loaded plugins every hour
                for plugin in self.plugins:
                    try:
                        events = plugin.collect()
                        for event in events:
                            self.log_violation(
                                device_id=event.get("device_id"),
                                device_name=event.get("device_name"),
                                attempted_target=event.get("attempted_target"),
                                metadata=event.get("metadata")
                            )
                    except Exception as e:
                        logger.error(f"Error running plugin {plugin.plugin_name}: {e}")
                
                # Maintenance & 96-hour retention purge
                self.purge_expired_records()
                time.sleep(3600)
                
        except KeyboardInterrupt:
            logger.info("Edge agent stopped gracefully. Cleaning up plugins...")
            for plugin in self.plugins:
                plugin.cleanup()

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
            config["CentralEngine"] = {
                "server_ip": "192.168.1.100",
                "server_port": "8443",
                "use_tls": "yes",
                "node_auth_token": "change_this_to_a_secure_shared_secret_key"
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
            AND timestamp >= datetime('now', '-1 day')
        """, (device_id, attempted_target))
        row = cursor.fetchone()
        
        if row:
            record_id, current_count = row
            new_count = current_count + 1
            cursor.execute("""
                UPDATE ai_violations 
                SET attempt_count_24h = ?, timestamp = CURRENT_TIMESTAMP 
                WHERE id = ?
            """, (new_count, record_id))
            logger.info(f"Aggregated violation for device {device_id}: target '{attempted_target}' (Count: {new_count})")
        else:
            cursor.execute("""
                INSERT INTO ai_violations (device_id, device_name, site_location, attempted_target, http_status_code, attempt_count_24h, metadata)
                VALUES (?, ?, ?, ?, 403, 1, ?)
            """, (device_id, device_name, self.site, attempted_target, str(metadata or {})))
            logger.info(f"Recorded new violation for device {device_id} targeting '{attempted_target}'")
            
        conn.commit()
        conn.close()

    def run_agent_loop(self):
        """Simulates the background daemon execution loop."""
        logger.info(f"Remote Edge Agent started for site: [{self.site}] pointing to Central Hub: [{self.server_ip}:{self.server_port}]")
        
        # Example test emission to verify buffer integrity
        self.log_violation(
            device_id="DEV-CLINIC-042",
            device_name="RECEPTION-PC-01",
            attempted_target="api.openai.com",
            metadata={"source": "GPO_Browser_Block", "vector_state": "active"}
        )
        
        logger.info("Edge agent daemon running. Press Ctrl+C to exit.")
        try:
            while True:
                # Background heartbeat & retention maintenance every hour
                time.sleep(3600)
                self.purge_expired_records()
        except KeyboardInterrupt:
            logger.info("Edge agent stopped gracefully by administrator.")

if __name__ == "__main__":
    agent = RemoteEdgeNode()
    agent.run_agent_loop()
