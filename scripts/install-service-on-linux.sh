#!/bin/bash
# Hermes Session Manager — Linux Install Script
# One-command install with systemd service

set -e

REPO_URL="https://github.com/fuzzzybot/hermes-session-manager"
INSTALL_DIR="${HOME}/.local/share/hermes-session-manager"
LOG_DIR="${HOME}/.hermes/logs"
SERVICE_NAME="hermes-session-manager"
PORT="${HERMES_MONITOR_PORT:-8080}"

echo "=== Hermes Session Manager — Linux Installer ==="
echo ""

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "ERROR: python3 not found. Install it with your package manager."
    exit 1
fi

PYTHON_VERSION=$(python3 -c 'import sys; print(sys.version_info[:2] >= (3, 9))')
if [ "$PYTHON_VERSION" != "True" ]; then
    echo "ERROR: Python 3.9+ required"
    exit 1
fi

# Create install directory
mkdir -p "${INSTALL_DIR}"
cd "${INSTALL_DIR}"

# Clone or update
if [ -d ".git" ]; then
    echo "Updating existing install..."
    git pull origin main
else
    echo "Cloning from ${REPO_URL}..."
    git clone "${REPO_URL}" .
fi

# Install package
echo "Installing Python package..."
pip3 install --user -e . --quiet

# Create systemd user service
SYSTEMD_DIR="${HOME}/.config/systemd/user"
mkdir -p "${SYSTEMD_DIR}"

cat > "${SYSTEMD_DIR}/${SERVICE_NAME}.service" <<EOF
[Unit]
Description=Hermes Session Manager
After=network.target

[Service]
Type=simple
ExecStart=$(python3 -c "import hermes_session_manager.cli; print('hermes-monitor')" 2>/dev/null || echo "${HOME}/.local/bin/hermes-monitor") --port ${PORT}
Restart=always
RestartSec=5
Environment=HERMES_LOG_DIR=${LOG_DIR}

[Install]
WantedBy=default.target
EOF

# Enable and start
systemctl --user daemon-reload
systemctl --user enable "${SERVICE_NAME}"
systemctl --user restart "${SERVICE_NAME}"

echo ""
echo "=== Installation Complete ==="
echo ""
echo "Dashboard:     http://localhost:${PORT}"
echo "Status:        systemctl --user status ${SERVICE_NAME}"
echo "Logs:          journalctl --user -u ${SERVICE_NAME} -f"
echo "Stop:          systemctl --user stop ${SERVICE_NAME}"
echo ""
echo "To run manually instead:"
echo "  hermes-monitor --port ${PORT}"
