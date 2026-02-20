import json
import os
import logging

CONFIG_FILE = os.path.join(os.path.dirname(__file__), 'config', 'config.json')

class ConfigManager:
    def __init__(self):
        self.config_file = CONFIG_FILE
        self.config = self.load_config()

    def load_config(self):
        if not os.path.exists(self.config_file):
            return self.get_default_config()
        try:
            with open(self.config_file, 'r') as f:
                return json.load(f)
        except Exception as e:
            logging.error(f"Failed to load config: {e}")
            return self.get_default_config()

    def save_config(self):
        try:
            with open(self.config_file, 'w') as f:
                json.dump(self.config, f, indent=4)
        except Exception as e:
            logging.error(f"Failed to save config: {e}")

    def get_default_config(self):
        return {
            "core": "sing-box",
            "log_level": "info",
            "nodes": [],
            "active_node_index": -1,
            "routing_mode": "global",  # global, rule, direct
            "tproxy_port": 12345,
            "dns_port": 5353,
            "local_dns": "223.5.5.5",
            "remote_dns": "8.8.8.8"
        }

    def get(self, key, default=None):
        return self.config.get(key, default)

    def set(self, key, value):
        self.config[key] = value
        self.save_config()

    def add_node(self, node):
        self.config['nodes'].append(node)
        self.save_config()

    def remove_node(self, index):
        if 0 <= index < len(self.config['nodes']):
            self.config['nodes'].pop(index)
            # Adjust active node index if needed
            if self.config['active_node_index'] == index:
                self.config['active_node_index'] = -1
            elif self.config['active_node_index'] > index:
                self.config['active_node_index'] -= 1
            self.save_config()

    def get_active_node(self):
        idx = self.config.get('active_node_index', -1)
        if 0 <= idx < len(self.config['nodes']):
            return self.config['nodes'][idx]
        return None
