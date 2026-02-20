from flask import Flask, render_template, jsonify, request
from flask_httpauth import HTTPBasicAuth
import os
import logging
import time
from config_manager import ConfigManager
from core_manager import CoreManager
from network_manager import NetworkManager

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__)
auth = HTTPBasicAuth()

# Initialize Managers
cm = ConfigManager()
nm = NetworkManager(cm)
core = CoreManager(cm)

# Basic Auth Configuration
# Default credentials: admin / passwall
# In a real scenario, this should be configurable
users = {
    "admin": "passwall"
}

@auth.verify_password
def verify_password(username, password):
    if username in users and \
            users.get(username) == password:
        return username

# Helper to check service status
def get_service_status():
    core_running = core.is_running()
    # Basic check if nftables rules are applied (checking if table exists)
    nft_active = False
    try:
        # Check if table 'passwall' exists
        res = nm._run_cmd("nft list table inet passwall >/dev/null 2>&1")
        nft_active = res
    except:
        pass

    return {
        "core_running": core_running,
        "nft_active": nft_active,
        "active_node": cm.get_active_node()
    }

@app.route('/')
@auth.login_required
def index():
    return render_template('index.html')

@app.route('/api/status')
@auth.login_required
def status():
    return jsonify(get_service_status())

@app.route('/api/toggle', methods=['POST'])
@auth.login_required
def toggle():
    data = request.json
    action = data.get('action')

    if action == 'start':
        if core.start():
            if nm.setup_tproxy():
                return jsonify({"status": "success", "message": "Service started"})
            else:
                core.stop() # Rollback
                return jsonify({"status": "error", "message": "Failed to setup firewall"}), 500
        else:
             return jsonify({"status": "error", "message": "Failed to start core"}), 500

    elif action == 'stop':
        nm.flush_tproxy()
        core.stop()
        return jsonify({"status": "success", "message": "Service stopped"})

    return jsonify({"status": "error", "message": "Invalid action"}), 400

@app.route('/api/nodes', methods=['GET', 'POST', 'DELETE'])
@auth.login_required
def nodes():
    if request.method == 'GET':
        return jsonify({
            "nodes": cm.get('nodes', []),
            "active_index": cm.get('active_node_index', -1)
        })

    if request.method == 'POST':
        data = request.json
        if 'select' in data:
            # Select active node
            idx = data.get('index')
            cm.set('active_node_index', idx)
            # If running, restart to apply new node
            if core.is_running():
                core.restart()
            return jsonify({"status": "success", "message": "Node selected"})

        elif 'node' in data:
            # Add new node
            node = data.get('node')
            # Validate node structure minimally
            if not isinstance(node, dict) or 'type' not in node or 'tag' not in node:
                 return jsonify({"status": "error", "message": "Invalid node format"}), 400

            cm.add_node(node)
            return jsonify({"status": "success", "message": "Node added"})

    if request.method == 'DELETE':
        idx = int(request.args.get('index'))
        cm.remove_node(idx)
        return jsonify({"status": "success", "message": "Node removed"})

    return jsonify({"status": "error"}), 400

@app.route('/api/settings', methods=['GET', 'POST'])
@auth.login_required
def settings():
    if request.method == 'GET':
        return jsonify({
            "routing_mode": cm.get('routing_mode', 'global'),
            "local_dns": cm.get('local_dns', '223.5.5.5'),
            "remote_dns": cm.get('remote_dns', '8.8.8.8'),
            "tproxy_port": cm.get('tproxy_port', 12345),
            "dns_port": cm.get('dns_port', 5353),
            "core": cm.get('core', 'sing-box')
        })

    if request.method == 'POST':
        data = request.json
        for key in ['routing_mode', 'local_dns', 'remote_dns', 'tproxy_port', 'dns_port', 'core']:
            if key in data:
                cm.set(key, data[key])

        # Restart if running to apply settings
        if core.is_running():
            core.restart()
            nm.setup_tproxy() # Re-apply network rules if ports changed

        return jsonify({"status": "success", "message": "Settings saved"})

@app.route('/api/logs')
@auth.login_required
def logs():
    # Read core log (sing-box.log or xray_access.log/xray_error.log)
    # Simplified to just read sing-box.log for now or xray_error.log based on core
    core_name = cm.get('core', 'sing-box')
    log_file = "sing-box.log"
    if core_name == 'xray':
        log_file = "xray_error.log"

    log_path = os.path.join(os.path.dirname(__file__), 'config', log_file)
    if os.path.exists(log_path):
        with open(log_path, 'r') as f:
            # Read last 100 lines
            lines = f.readlines()[-100:]
            return jsonify({"logs": "".join(lines)})
    return jsonify({"logs": f"No logs found at {log_path}."})

if __name__ == '__main__':
    # Use 0.0.0.0 to listen on all interfaces
    app.run(host='0.0.0.0', port=5000)
