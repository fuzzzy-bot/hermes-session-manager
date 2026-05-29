# Hermes Session Manager

Real-time session monitor for [Hermes Agent](https://github.com/NousResearch/hermes-agent). Watch live tool calls, conversation turns, file operations, and API calls across all your AI sessions — on a dedicated monitor, phone, or any browser.

![Dashboard Preview](https://user-images.githubusercontent.com/placeholder/dashboard.png)

## What It Shows

| Feature | Description |
|---------|-------------|
| **Live Events** | Real-time stream of prompts, responses, tool calls, file ops, terminal commands, API calls, errors |
| **Session Cards** | Every conversation as a card with platform (CLI/Telegram/Discord), status, stats |
| **Expandable Details** | Click any event for the **full** raw log line — no truncation, no summaries |
| **Tool Call Inspector** | Arguments and results for every tool invocation, with JSON formatting |
| **Conversation History** | Full user prompts + assistant responses per turn, with token counts and finish reasons |
| **Per-Session Stats** | Messages, tool calls, file ops, API calls, errors, latency per session |
| **Auto-Idle Detection** | Sessions mark themselves idle after 60s of inactivity |

## Quick Start

### macOS (One Command)

```bash
curl -fsSL https://raw.githubusercontent.com/fuzzzy-bot/hermes-session-manager/main/scripts/install-service-on-macos.sh | bash
```

Then open http://localhost:8080

### Linux (One Command)

```bash
curl -fsSL https://raw.githubusercontent.com/fuzzzy-bot/hermes-session-manager/main/scripts/install-service-on-linux.sh | bash
```

### Manual Install (Any Platform)

```bash
git clone https://github.com/fuzzzybot/hermes-session-manager.git
cd hermes-session-manager
pip install -e .
hermes-monitor
```

Open http://localhost:8080 in your browser.

## Requirements

- Python 3.9+
- Hermes Agent running (generates logs in `~/.hermes/logs/`)

## Configuration

All via environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `HERMES_LOG_DIR` | `~/.hermes/logs` | Where Hermes writes gateway.log and agent.log |
| `HERMES_MONITOR_HOST` | `0.0.0.0` | Bind address |
| `HERMES_MONITOR_PORT` | `8080` | Dashboard port |
| `HERMES_MONITOR_MAX_EVENTS` | `500` | Events kept in memory |
| `HERMES_MONITOR_IDLE_TIMEOUT` | `60` | Seconds before session goes idle |

Example:

```bash
HERMES_MONITOR_PORT=3000 hermes-monitor
```

## Architecture

```
Hermes Agent ──► ~/.hermes/logs/ ──► hermes-session-manager ──► WebSocket ──► Browser
                 ├── gateway.log         (FastAPI + uvicorn)
                 ├── agent.log
                 └── monitor_feed.jsonl
```

The monitor reads three log sources:

1. **`monitor_feed.jsonl`** — Structured JSON-lines feed (primary, if available)
2. **`gateway.log`** — Gateway events (fallback)
3. **`agent.log`** — Agent conversation turns, tool calls, API calls (fallback)

## API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /` | Dashboard HTML |
| `WS /ws` | Real-time WebSocket events |
| `GET /api/sessions` | List all sessions |
| `GET /api/sessions/{id}` | Session details (events + tool calls + conversation) |
| `GET /api/sessions/{id}/events` | Session events |
| `GET /api/sessions/{id}/tool_calls` | Session tool calls |
| `GET /api/sessions/{id}/conversation` | Session conversation turns |
| `GET /api/stats` | Global stats |
| `GET /api/events` | Recent events |

## Running as a Service

### macOS (launchd)

The install script creates `~/Library/LaunchAgents/ai.hermes.session-manager.plist`.

```bash
# Check status
launchctl list | grep ai.hermes.session-manager

# Stop
launchctl unload ~/Library/LaunchAgents/ai.hermes.session-manager.plist

# Start
launchctl load ~/Library/LaunchAgents/ai.hermes.session-manager.plist
```

### Linux (systemd)

The install script creates a user service.

```bash
# Check status
systemctl --user status hermes-session-manager

# View logs
journalctl --user -u hermes-session-manager -f

# Stop / start
systemctl --user stop hermes-session-manager
systemctl --user start hermes-session-manager
```

## Development

```bash
git clone https://github.com/fuzzzybot/hermes-session-manager.git
cd hermes-session-manager
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
hermes-monitor --reload
```

Run tests:

```bash
pytest
```

## License

MIT
