import subprocess
import logging
import os

class NetworkManager:
    def __init__(self, config_manager):
        self.cm = config_manager
        self.tproxy_port = int(self.cm.get('tproxy_port', 12345))
        self.dns_port = int(self.cm.get('dns_port', 5353))

    def _run_cmd(self, cmd):
        try:
            logging.info(f"Running command: {cmd}")
            subprocess.run(cmd, shell=True, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except subprocess.CalledProcessError:
            return False

    def setup_tproxy(self):
        logging.info("Setting up TProxy...")

        # 1. Setup IP rules and routes for TProxy
        # Ensure rules/routes don't already exist to avoid errors (or ignore errors)
        self._run_cmd("ip rule add fwmark 1 lookup 100")
        self._run_cmd("ip route add local 0.0.0.0/0 dev lo table 100")
        self._run_cmd("ip -6 rule add fwmark 1 lookup 100")
        self._run_cmd("ip -6 route add local ::/0 dev lo table 100")

        # 2. Apply nftables rules
        # Using formatted string for ports
        nft_rules = f"""
        table inet passwall {{
            chain prerouting {{
                type filter hook prerouting priority mangle; policy accept;

                # Ignore Local LAN traffic (Private IPs)
                ip daddr {{ 127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/4 }} return
                ip6 daddr {{ ::1/128, fc00::/7, fe80::/10, ff00::/8 }} return

                # DNS Redirection (UDP/TCP 53 -> DNS Port {self.dns_port})
                udp dport 53 tproxy to :{self.dns_port} meta mark set 1 accept
                tcp dport 53 tproxy to :{self.dns_port} meta mark set 1 accept

                # General Traffic Redirection (TCP/UDP -> TProxy Port {self.tproxy_port})
                meta l4proto {{ tcp, udp }} tproxy to :{self.tproxy_port} meta mark set 1 accept
            }}

            chain output {{
                 # Local Output Chain - Placeholder for future feature
                 # type route hook output priority mangle; policy accept;
            }}
        }}
        """

        try:
            process = subprocess.Popen(['nft', '-f', '-'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            stdout, stderr = process.communicate(input=nft_rules)
            if process.returncode != 0:
                logging.error(f"Failed to apply nftables rules: {stderr}")
                return False
            return True
        except Exception as e:
            logging.error(f"Error applying nftables: {e}")
            return False

    def flush_tproxy(self):
        logging.info("Flushing TProxy rules...")

        # 1. Remove nftables table
        self._run_cmd("nft delete table inet passwall")

        # 2. Remove IP rules and routes
        # We try to remove them, ignoring if they don't exist
        self._run_cmd("ip route del local 0.0.0.0/0 dev lo table 100")
        self._run_cmd("ip rule del fwmark 1 lookup 100")
        self._run_cmd("ip -6 route del local ::/0 dev lo table 100")
        self._run_cmd("ip -6 rule del fwmark 1 lookup 100")

        return True

    def check_nftables(self):
        # Verify if nftables is installed and working
        return self._run_cmd("nft list tables")
