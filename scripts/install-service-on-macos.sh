#!/bin/bash
# Hermes Session Manager — macOS Install Script
# One-command install with launchd service

set -e

REPO_URL="https://github.com/fuzzzy-bot/hermes-session-manager"
INSTALL_DIR="${HOME}/.local/share/hermes-session-manager"
LOG_DIR="${HOME}/.hermes/logs"
PLIST_NAME="ai.hermes.session-manager.plist"
PLIST_PATH="${HOME}/Library/LaunchAgents/${PLIST_NAME}"
PORT="${HERMES_MONITOR_PORT:-8080}"

echo "=== Hermes Session Manager — macOS Service Installer ==="
echo ""

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "ERROR: python3 not found. Install it first:"
    echo "  brew install python3"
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
pip3 install -e . --quiet

# Create launchd plist
cat > "${PLIST_PATH}" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>ai.hermes.session-manager</string>
    <key>ProgramArguments</key>
    <array>
        <string>$(which python3)</string>
        <string>-m</string>
        <string>hermes_session_manager.cli</string>
        <string>--port</string>
        <string>${PORT}</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>${HOME}/.hermes/logs/session-manager.log</string>
    <key>StandardErrorPath</key>
    <string>${HOME}/.hermes/logs/session-manager.error.log</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>HERMES_LOG_DIR</key>
        <string>${LOG_DIR}</string>
        <key>PATH</key>
        <string>/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin</string>
    </dict>
</dict>
</plist>
EOF

# Load service
launchctl unload "${PLIST_PATH}" 2>/dev/null || true
launchctl load "${PLIST_PATH}"

echo ""
echo "=== Installation Complete ==="
echo ""
echo "Dashboard:     http://localhost:${PORT}"
echo "Service:       launchctl list | grep ai.hermes.session-manager"
echo "Logs:          ${HOME}/.hermes/logs/session-manager.log"
echo "Uninstall:     launchctl unload ${PLIST_PATH}"
echo ""
echo "To run manually instead:"
echo "  hermes-monitor --port ${PORT}"
