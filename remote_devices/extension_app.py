import os
import time
import json
import sqlite3
import configparser
import logging
import importlib.util
import glob
from datetime import datetime, timedelta

try:
    from plugin_base import EdgeSecurityPlugin
except ImportError:
    EdgeSecurityPlugin = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Configure logging for the edge node telemetry service
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(os.path.join(BASE_DIR, "extension_agent.log")),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("ExtensionAgent")


class RemoteEdgeNode:
    def __init__(self, config_path=None):
        self.config_path = config_path or os.path.join(BASE_DIR, "node_config.conf")
        self.config = self._load_configuration()

        # Parse site and central server settings from config
        self.site = self.config.get("SiteSettings", "site", fallback="unknown_site")
        self.subnet = self.config.get("SiteSettings", "subnet", fallback="10.0.0.0/16")
        self.domain_controller = self.config.get("SiteSettings", "domain_controller", fallback="dc01.corp.local")

        # Central Engine Routing
        self.server_ip = self.config.get("CentralEngine", "server_ip", fallback="127.0.0.1")
        self.server_port = self.config.getint("CentralEngine", "server_port", fallback=8443)
        self.use_tls = self.config.getboolean("CentralEngine", "use_tls", fallback=True)
        self.auth_token = self.config.get("CentralEngine", "node_auth_token", fallback="")

        # Local SQLite buffer path for the rolling retention window
        self.db_path = os.path.join(BASE_DIR, "ai_violators.db")
        self.plugins = []
        self._initialize_local_db()

    def _is_valid_plugin_class(self, item):
        if not isinstance(item, type):
            return False
        if EdgeSecurityPlugin is not None:
            return issubclass(item, EdgeSecurityPlugin) and item is not EdgeSecurityPlugin
        return hasattr(item, "collect") and callable(getattr(item, "collect"))

    def load_plugins(self):
        """Dynamically discovers and loads all security plugins from the plugins/ directory."""
        self.plugins = []
        plugin_pattern = os.path.join(BASE_DIR, "plugins", "*.py")
        plugin_files = glob.glob(plugin_pattern)

        for file_path in plugin_files:
            module_name = os.path.basename(file_path)[:-3]
            if module_name.startswith("__"):
                continue
            try:
                spec = importlib.util.spec_from_file_location(module_name, file_path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)

                for item_name in dir(mod):
                    item = getattr(mod, item_name)
                    if self._is_valid_plugin_class(item):
                        plugin_instance = item(self)
                        if hasattr(plugin_instance, "setup"):
                            plugin_instance.setup()
                        self.plugins.append(plugin_instance)
                        logger.info(f"Loaded extension plugin: [{item_name}]")
            except Exception as e:
                logger.error(f"Failed to load plugin from {file_path}: {e}")

    def _load_configuration(self):
        """Loads or creates a default node configuration file."""
        config = configparser.ConfigParser()
        if not os.path.exists(self.config_path):
            logger.warning(f"Config file {self.config_path} not found. Generating default template.")
            config["SiteSettings"] = {
                "site": "site_alpha",
                "subnet": "192.168.1.0/24",
                "domain_controller": "dc01.corp.local",
                "mdm_connector": "yes"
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
            with open(self.config_path, "w", encoding="utf-8") as configfile:
                config.write(configfile)
        else:
            config.read(self.config_path, encoding="utf-8")
        return config

    def _initialize_local_db(self):
        """Initializes the local SQLite buffer enforcing the rolling retention policy."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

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
        """Enforces the rolling retention window by removing records older than configured hours."""
        retention_hours = self.config.getint("Telemetry", "buffer_retention_hours", fallback=96)
        cutoff_time = datetime.now() - timedelta(hours=retention_hours)

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM ai_violations WHERE timestamp < ?",
            (cutoff_time.strftime("%Y-%m-%d %H:%M:%S"),),
        )
        deleted_count = cursor.rowcount
        conn.commit()
        conn.close()

        if deleted_count > 0:
            logger.info(f"Purged {deleted_count} expired telemetry record(s) older than {retention_hours} hours.")

    def log_violation(self, device_id, device_name, attempted_target, metadata=None):
        """Logs an intercepted policy/bypass event into the local rolling buffer."""
        if not device_id or not attempted_target:
            return

        self.purge_expired_records()

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, attempt_count_24h FROM ai_violations
            WHERE device_id = ? AND attempted_target = ?
            AND timestamp >= datetime('now', '-1 day')
        """, (device_id, attempted_target))
        row = cursor.fetchone()

        serialized_meta = json.dumps(metadata or {}) if not isinstance(metadata, str) else metadata

        if row:
            record_id, current_count = row
            new_count = current_count + 1
            cursor.execute("""
                UPDATE ai_violations
                SET attempt_count_24h = ?, timestamp = CURRENT_TIMESTAMP, metadata = ?
                WHERE id = ?
            """, (new_count, serialized_meta, record_id))
            logger.info(f"Aggregated violation for device {device_id}: target '{attempted_target}' (Count: {new_count})")
        else:
            cursor.execute("""
                INSERT INTO ai_violations (
                    device_id, device_name, site_location, attempted_target,
                    http_status_code, attempt_count_24h, metadata
                )
                VALUES (?, ?, ?, ?, 403, 1, ?)
            """, (device_id, device_name, self.site, attempted_target, serialized_meta))
            logger.info(f"Recorded new violation for device {device_id} targeting '{attempted_target}'")

        conn.commit()
        conn.close()

    def run_agent_loop(self):
        """Daemon execution loop with dynamic plugin polling and retention maintenance."""
        logger.info(
            f"Remote Edge Agent started for site: [{self.site}] "
            f"pointing to Central Hub: [{self.server_ip}:{self.server_port}]"
        )
        self.load_plugins()

        logger.info("Edge agent daemon running with active plugins. Press Ctrl+C to exit.")
        try:
            while True:
                for plugin in self.plugins:
                    plugin_name = getattr(plugin, "plugin_name", plugin.__class__.__name__)
                    try:
                        events = plugin.collect() or []
                        for event in events:
                            self.log_violation(
                                device_id=event.get("device_id"),
                                device_name=event.get("device_name"),
                                attempted_target=event.get("attempted_target"),
                                metadata=event.get("metadata"),
                            )
                    except Exception as e:
                        logger.error(f"Error running plugin {plugin_name}: {e}")

                self.purge_expired_records()
                time.sleep(3600)
        except KeyboardInterrupt:
            logger.info("Edge agent stopped gracefully. Cleaning up plugins...")
            for plugin in self.plugins:
                if hasattr(plugin, "cleanup"):
                    try:
                        plugin.cleanup()
                    except Exception as e:
                        logger.error(f"Error cleaning up plugin: {e}")


if __name__ == "__main__":
    agent = RemoteEdgeNode()
    agent.run_agent_loop()
