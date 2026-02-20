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

        # Check for GeoIP/Geosite files
        if core_name == 'sing-box':
            geoip_path = os.path.join(BIN_DIR, 'geoip.db')
            geosite_path = os.path.join(BIN_DIR, 'geosite.db')
            if not os.path.exists(geoip_path) or not os.path.exists(geosite_path):
                 logging.error(f"Missing geoip.db or geosite.db in {BIN_DIR}")
                 return False
        elif core_name == 'xray':
            geoip_path = os.path.join(BIN_DIR, 'geoip.dat')
            geosite_path = os.path.join(BIN_DIR, 'geosite.dat')
            if not os.path.exists(geoip_path) or not os.path.exists(geosite_path):
                 logging.error(f"Missing geoip.dat or geosite.dat in {BIN_DIR}")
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
                text=True,
                cwd=BIN_DIR # Set CWD to bin dir so it finds geo files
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
                "type": "tproxy",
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
        # Basic Xray Config Generation
        config = {
            "log": {
                "loglevel": "warning",
                "access": os.path.join(CONFIG_DIR, "xray_access.log"),
                "error": os.path.join(CONFIG_DIR, "xray_error.log")
            },
            "inbounds": [
                {
                    "tag": "tproxy-in",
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
                        "destOverride": ["http", "tls", "quic"]
                    }
                },
                {
                    "tag": "dns-in",
                    "port": int(self.cm.get('dns_port', 5353)),
                    "protocol": "dokodemo-door",
                    "settings": {
                        "address": "8.8.8.8", # Dummy destination, will be routed
                        "port": 53,
                        "network": "tcp,udp",
                        "followRedirect": True
                    },
                    "streamSettings": {
                        "sockopt": {
                            "tproxy": "tproxy"
                        }
                    }
                }
            ],
            "outbounds": [
                {"protocol": "freedom", "tag": "direct"},
                {"protocol": "blackhole", "tag": "block"},
                {"protocol": "dns", "tag": "dns-out"}
            ],
            "routing": {
                "domainStrategy": "AsIs",
                "rules": [
                    {"type": "field", "inboundTag": ["dns-in"], "outboundTag": "dns-out"},
                    {"type": "field", "outboundTag": "direct", "domain": ["geosite:cn"]},
                    {"type": "field", "outboundTag": "direct", "ip": ["geoip:cn", "geoip:private"]},
                    {"type": "field", "outboundTag": "block", "domain": ["geosite:category-ads-all"]}
                ]
            },
            "dns": {
                "servers": [
                    {
                        "address": "8.8.8.8",
                        "port": 53,
                        "domains": ["geosite:google"]
                    },
                    {
                        "address": self.cm.get('local_dns', '223.5.5.5'),
                        "port": 53,
                        "domains": ["geosite:cn"]
                    },
                    "1.1.1.1"
                ]
            }
        }

        node = self.cm.get_active_node()
        if node:
            # Attempt to convert active node to Xray format
            try:
                xray_outbound = self._convert_to_xray_outbound(node)
                if xray_outbound:
                    config['outbounds'].insert(0, xray_outbound)
                    # Add routing rule for proxy
                    mode = self.cm.get('routing_mode', 'global')
                    if mode == 'global':
                         config['routing']['rules'].append({"type": "field", "outboundTag": "proxy", "network": "tcp,udp"})
                    elif mode == 'rule':
                         config['routing']['rules'].append({"type": "field", "outboundTag": "proxy", "network": "tcp,udp"}) # Default fallback
            except Exception as e:
                logging.error(f"Failed to convert node for Xray: {e}")

        config_path = os.path.join(CONFIG_DIR, 'xray.json')
        try:
            with open(config_path, 'w') as f:
                json.dump(config, f, indent=4)
            return config_path
        except Exception as e:
            logging.error(f"Failed to write xray config: {e}")
            return None

    def _convert_to_xray_outbound(self, node):
        """
        Rudimentary conversion from generic/Sing-box node format to Xray outbound.
        Assumes node dict has keys: type, server, server_port, uuid/password, etc.
        """
        node_type = node.get('type')
        if not node_type:
            return None

        outbound = {
            "tag": "proxy",
            "protocol": "",
            "settings": {},
            "streamSettings": {}
        }

        if node_type == 'vless':
            outbound['protocol'] = 'vless'
            outbound['settings'] = {
                "vnext": [{
                    "address": node.get('server'),
                    "port": int(node.get('server_port', 443)),
                    "users": [{
                        "id": node.get('uuid'),
                        "encryption": "none",
                        "flow": node.get('flow', '')
                    }]
                }]
            }
            if node.get('tls'):
                outbound['streamSettings']['security'] = 'tls'
                outbound['streamSettings']['tlsSettings'] = {
                    "serverName": node.get('host', node.get('server'))
                }
            if node.get('transport') == 'ws':
                outbound['streamSettings']['network'] = 'ws'
                outbound['streamSettings']['wsSettings'] = {
                    "path": node.get('path', '/')
                }
            elif node.get('transport') == 'grpc':
                outbound['streamSettings']['network'] = 'grpc'
                outbound['streamSettings']['grpcSettings'] = {
                    "serviceName": node.get('service_name', '')
                }

        elif node_type == 'vmess':
            outbound['protocol'] = 'vmess'
            outbound['settings'] = {
                "vnext": [{
                    "address": node.get('server'),
                    "port": int(node.get('server_port', 443)),
                    "users": [{
                        "id": node.get('uuid'),
                        "alterId": int(node.get('alterId', 0)),
                        "security": node.get('security', 'auto')
                    }]
                }]
            }
            # Similar stream settings as VLESS... (Simplified for brevity)
            if node.get('tls'):
                outbound['streamSettings']['security'] = 'tls'
            if node.get('transport') == 'ws':
                 outbound['streamSettings']['network'] = 'ws'

        elif node_type == 'trojan':
             outbound['protocol'] = 'trojan'
             outbound['settings'] = {
                "servers": [{
                    "address": node.get('server'),
                    "port": int(node.get('server_port', 443)),
                    "password": node.get('password')
                }]
             }
             if node.get('tls'): # Trojan usually implies TLS
                outbound['streamSettings']['security'] = 'tls'

        else:
            logging.warning(f"Unsupported node type for Xray conversion: {node_type}")
            return None

        return outbound
