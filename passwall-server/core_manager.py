import json
import os
import subprocess
import logging
import signal
import sys

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

BIN_DIR = os.path.join(os.path.dirname(__file__), 'bin')
CONFIG_DIR = os.path.join(os.path.dirname(__file__), 'config')

class CoreManager:
    def __init__(self, config_manager):
        self.cm = config_manager
        self.process = None

    def get_core_name(self):
        return self.cm.get('core', 'sing-box')

    def get_binary_path(self):
        return os.path.join(BIN_DIR, self.get_core_name())

    def is_running(self):
        if self.process and self.process.poll() is None:
            return True
        return False

    def start(self):
        if self.is_running():
            logging.info(f"{self.get_core_name()} is already running.")
            return True

        core_name = self.get_core_name()
        bin_path = self.get_binary_path()

        # Check if binary exists
        if not os.path.exists(bin_path):
            logging.error(f"Binary not found at {bin_path}")
            return False

        # Generate config
        config_path = self.generate_config()
        if not config_path:
            return False

        try:
            cmd = []
            if core_name == 'sing-box':
                cmd = [bin_path, 'run', '-c', config_path]
            elif core_name == 'xray':
                cmd = [bin_path, 'run', '-c', config_path]

            logging.info(f"Starting {core_name} with command: {' '.join(cmd)}")

            # Start process in background
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            return True
        except Exception as e:
            logging.error(f"Failed to start {core_name}: {e}")
            return False

    def stop(self):
        if self.process:
            logging.info(f"Stopping {self.get_core_name()}...")
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
            self.process = None

    def restart(self):
        self.stop()
        return self.start()

    def generate_config(self):
        core_name = self.get_core_name()
        if core_name == 'sing-box':
            return self._generate_singbox_config()
        elif core_name == 'xray':
            return self._generate_xray_config()
        else:
            logging.error(f"Unsupported core: {core_name}")
            return None

    def _generate_singbox_config(self):
        node = self.cm.get_active_node()
        # Default node if none selected
        if not node:
            logging.warning("No active node selected. Using direct mode.")
            node = {"type": "direct", "tag": "proxy"}
        else:
             # Ensure tag is proxy
             node['tag'] = "proxy"

        # TProxy Inbound
        inbounds = [
            {
                "type": "tproxy",
                "tag": "tproxy-in",
                "listen": "::",
                "listen_port": int(self.cm.get('tproxy_port', 12345)),
                "sniff": True,
                "sniff_override_destination": True
            },
            # DNS Inbound (Direct, but handles DNS traffic redirected by nftables)
            {
                "type": "direct",
                "tag": "dns-in",
                "listen": "::",
                "listen_port": int(self.cm.get('dns_port', 5353)),
                "sniff": True,
                "sniff_override_destination": True
            }
        ]

        # DNS Configuration
        dns = {
            "servers": [
                {"tag": "google", "address": "8.8.8.8", "detour": "proxy"},
                {"tag": "local", "address": self.cm.get('local_dns', '223.5.5.5'), "detour": "direct"},
                {"tag": "block", "address": "rcode://success"}
            ],
            "rules": [
                {"outbound": "any", "server": "local"}, # Default rule, can be refined
                {"geosite": "cn", "server": "local"},
                {"geosite": "category-ads-all", "server": "block"}
            ],
            "final": "google",
            "strategy": "ipv4_only"
        }

        # Outbounds
        outbounds = [
            node,
            {"type": "direct", "tag": "direct"},
            {"type": "block", "tag": "block"},
            {"type": "dns", "tag": "dns-out"}
        ]

        # Route Rules
        route_rules = [
            {"protocol": "dns", "outbound": "dns-out"},
            {"inbound": "dns-in", "outbound": "dns-out"},
            {"geosite": "category-ads-all", "outbound": "block"},
            {"geoip": "cn", "outbound": "direct"},
            {"geosite": "cn", "outbound": "direct"}
        ]

        # Handle Routing Modes
        mode = self.cm.get('routing_mode', 'global')
        if mode == 'global':
            # In global mode, everything goes to proxy except private/local
            route_rules.append({"geoip": "private", "outbound": "direct"})
            route_rules.append({"outbound": "proxy"})
        elif mode == 'direct':
            route_rules.insert(0, {"outbound": "direct"})
        else: # Rule mode
             route_rules.append({"geoip": "private", "outbound": "direct"})
             route_rules.append({"outbound": "proxy"}) # Default fallback

        config = {
            "log": {
                "level": self.cm.get('log_level', 'info'),
                "output": "sing-box.log",
                "timestamp": True
            },
            "dns": dns,
            "inbounds": inbounds,
            "outbounds": outbounds,
            "route": {
                "rules": route_rules,
                "auto_detect_interface": True,
                "final": "proxy"
            },
            "experimental": {
                "cache_file": {
                    "enabled": True,
                    "path": "cache.db"
                }
            }
        }

        config_path = os.path.join(CONFIG_DIR, 'sing-box.json')
        try:
            with open(config_path, 'w') as f:
                json.dump(config, f, indent=4)
            return config_path
        except Exception as e:
            logging.error(f"Failed to write sing-box config: {e}")
            return None

    def _generate_xray_config(self):
        # Placeholder for Xray configuration generation
        logging.warning("Xray configuration generation is not fully implemented yet.")
        # Basic skeleton for Xray
        config = {
            "log": {
                "loglevel": "warning"
            },
            "inbounds": [
                {
                    "port": int(self.cm.get('tproxy_port', 12345)),
                    "protocol": "dokodemo-door",
                    "settings": {
                        "network": "tcp,udp",
                        "followRedirect": True
                    },
                    "streamSettings": {
                        "sockopt": {
                            "tproxy": "tproxy"
                        }
                    },
                    "sniffing": {
                        "enabled": True,
                        "destOverride": ["http", "tls"]
                    }
                }
            ],
            "outbounds": [
                {"protocol": "freedom", "tag": "direct"},
                {"protocol": "blackhole", "tag": "block"}
            ],
            "routing": {
                "rules": [
                    {"type": "field", "outboundTag": "direct", "domain": ["geosite:cn"]},
                    {"type": "field", "outboundTag": "direct", "ip": ["geoip:cn", "geoip:private"]}
                ]
            }
        }

        node = self.cm.get_active_node()
        if node:
            # Add node outbound
            # This requires converting Sing-box node format to Xray format
            # For now, we just log a warning
            logging.warning("Node conversion to Xray format not implemented.")
            # config['outbounds'].insert(0, node)

        config_path = os.path.join(CONFIG_DIR, 'xray.json')
        try:
            with open(config_path, 'w') as f:
                json.dump(config, f, indent=4)
            return config_path
        except Exception as e:
            logging.error(f"Failed to write xray config: {e}")
            return None
