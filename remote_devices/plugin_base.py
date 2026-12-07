import logging

logger = logging.getLogger("PluginBase")


class EdgeSecurityPlugin:
    """
    Abstract base class for all remote edge telemetry plugins.
    Every new security check must inherit from this class and implement collect().
    """

    def __init__(self, agent_node):
        self.agent_node = agent_node
        self.plugin_name = self.__class__.__name__
        self.is_initialized = False

    def setup(self):
        """
        Optional setup routine for the plugin (e.g., creating custom dynamic tables,
        registering file system watchers, or hooking into local event logs).
        """
        self.is_initialized = True
        logger.info(f"Plugin [{self.plugin_name}] initialized successfully.")

    def collect(self):
        """
        Core execution method for the plugin.
        Must return a list of standardized violation/telemetry dictionaries
        that the core agent can ingest and log.

        Expected dict format:
        {
            "device_id": "...",
            "device_name": "...",
            "attempted_target": "...",
            "metadata": {...},
            # Optional deterministic SIEM / triage fields:
            "rule_id": "RULE-001",
            "severity": "high",
            "deterministic_match": True,
            "containment_action": "logged"
        }
        """
        raise NotImplementedError(f"Plugin {self.plugin_name} must implement the collect() method.")

    def cleanup(self):
        """Optional teardown routine when the agent stops or unloads the plugin."""
        logger.info(f"Plugin [{self.plugin_name}] shutting down.")
