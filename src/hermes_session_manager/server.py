"""Hermes Session Manager — FastAPI server with WebSocket real-time events."""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from starlette.websockets import WebSocket, WebSocketDisconnect

from .models import ConversationTurn, Event, Session, ToolCall
from .parser import LogParser


def _load_dashboard_html() -> str:
    """Load the embedded dashboard HTML or fall back to static file."""
    static_path = Path(__file__).parent / "static" / "dashboard.html"
    if static_path.exists():
        return static_path.read_text(encoding="utf-8")
    # Fallback minimal HTML if static file is missing
    return "<!DOCTYPE html><html><body><h1>Hermes Session Manager</h1><p>Dashboard HTML not found.</p></body></html>"

LOG_DIR = Path(os.environ.get("HERMES_LOG_DIR", str(Path.home() / ".hermes" / "logs")))
FEED_PATH = LOG_DIR / "monitor_feed.jsonl"
DEFAULT_MAX_EVENTS = 500
DEFAULT_SESSION_IDLE_TIMEOUT = 60


class LogTailer:
    """Tails Hermes logs and broadcasts structured events via WebSocket."""

    def __init__(
        self,
        log_dir: Optional[Path] = None,
        max_events: int = DEFAULT_MAX_EVENTS,
        idle_timeout: int = DEFAULT_SESSION_IDLE_TIMEOUT,
    ):
        self.log_dir = log_dir or LOG_DIR
        self.feed_path = self.log_dir / "monitor_feed.jsonl"
        self.max_events = max_events
        self.idle_timeout = idle_timeout

        self.events: list[Event] = []
        self.sessions: dict[str, Session] = {}
        self.current_session_id: Optional[str] = None
        self.current_task: str = "Idle"
        self.status: str = "idle"
        self.global_stats = {
            "messages": 0,
            "tool_calls": 0,
            "file_ops": 0,
            "api_calls": 0,
            "errors": 0,
            "sessions": 0,
            "subagents": 0,
        }
        self._clients: list[WebSocket] = []
        self._running = False
        self._last_activity = time.time()
        self._pending_tool_calls: dict[str, dict] = {}
        self._current_conversation_turn: Optional[ConversationTurn] = None
        self._conversation_turn_counter: dict[str, int] = {}
        self._feed_position: int = 0

        self.parser = LogParser(self)

    async def add_client(self, ws: WebSocket):
        self._clients.append(ws)
        await ws.send_json(self._state_dict())

    async def remove_client(self, ws: WebSocket):
        if ws in self._clients:
            self._clients.remove(ws)

    def _state_dict(self):
        sessions_list = []
        for s in sorted(
            self.sessions.values(), key=lambda x: x.start_time, reverse=True
        ):
            sessions_list.append(s.to_dict(include_events=False))
        return {
            "type": "state",
            "events": [
                {
                    "timestamp": e.timestamp,
                    "level": e.level,
                    "source": e.source,
                    "message": e.message,
                    "details": e.details,
                    "session_id": e.session_id,
                    "raw_line": e.raw_line,
                }
                for e in self.events[-50:]
            ],
            "sessions": sessions_list[:10],
            "current_task": self.current_task,
            "status": self.status,
            "stats": self.global_stats,
            "current_session_id": self.current_session_id,
        }

    async def _broadcast(self, data: dict):
        dead = []
        for client in self._clients:
            try:
                await client.send_json(data)
            except Exception:
                dead.append(client)
        for client in dead:
            if client in self._clients:
                self._clients.remove(client)

    def _get_or_create_session(self, session_id: str, platform: str = "unknown") -> Session:
        if session_id not in self.sessions:
            from datetime import datetime

            now = datetime.now().strftime("%H:%M:%S")
            self.sessions[session_id] = Session(
                id=session_id,
                platform=platform,
                start_time=now,
                last_activity=now,
            )
            self.global_stats["sessions"] = len(self.sessions)
        return self.sessions[session_id]

    async def tail_feed(self):
        """Tail the JSON-lines feed file as the primary data source."""
        while self._running:
            try:
                if not self.feed_path.exists():
                    await asyncio.sleep(1)
                    continue
                with open(
                    self.feed_path, "r", encoding="utf-8", errors="replace"
                ) as f:
                    f.seek(self._feed_position)
                    while self._running:
                        line = f.readline()
                        if not line:
                            await asyncio.sleep(0.2)
                            continue
                        event = self.parser.parse_feed_event(line)
                        if event:
                            self.events.append(event)
                            if len(self.events) > self.max_events:
                                self.events.pop(0)
                            await self._broadcast({
                                "type": "event",
                                "event": {
                                    "timestamp": event.timestamp,
                                    "level": event.level,
                                    "source": event.source,
                                    "message": event.message,
                                    "details": event.details,
                                    "session_id": event.session_id,
                                    "raw_line": event.raw_line,
                                },
                                "current_task": self.current_task,
                                "status": self.status,
                                "stats": self.global_stats,
                                "current_session_id": self.current_session_id,
                            })
                    self._feed_position = f.tell()
            except Exception as e:
                print(f"Error tailing feed {self.feed_path}: {e}")
                await asyncio.sleep(2)

    async def tail_file(self, filepath: Path, source: str):
        """Tail a plain text log file as fallback."""
        while self._running:
            try:
                if not filepath.exists():
                    await asyncio.sleep(1)
                    continue
                with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                    f.seek(0, 2)
                    while self._running:
                        line = f.readline()
                        if not line:
                            await asyncio.sleep(0.2)
                            continue
                        event = self.parser.parse_line(line, source)
                        if event:
                            self.events.append(event)
                            if len(self.events) > self.max_events:
                                self.events.pop(0)
                            await self._broadcast({
                                "type": "event",
                                "event": {
                                    "timestamp": event.timestamp,
                                    "level": event.level,
                                    "source": event.source,
                                    "message": event.message,
                                    "details": event.details,
                                    "session_id": event.session_id,
                                    "raw_line": event.raw_line,
                                },
                                "current_task": self.current_task,
                                "status": self.status,
                                "stats": self.global_stats,
                                "current_session_id": self.current_session_id,
                            })
            except Exception as e:
                print(f"Error tailing {filepath}: {e}")
                await asyncio.sleep(2)

    async def status_refresher(self):
        while self._running:
            await asyncio.sleep(5)
            now = time.time()
            if now - self._last_activity > self.idle_timeout and self.status == "working":
                self.status = "idle"
                self.current_task = "Idle"
                if (
                    self.current_session_id
                    and self.current_session_id in self.sessions
                ):
                    if self.sessions[self.current_session_id].status == "active":
                        self.sessions[self.current_session_id].status = "idle"
                await self._broadcast(self._state_dict())

    async def start(self):
        self._running = True
        await self._parse_historical_logs()
        await self._parse_historical_feed()
        await asyncio.gather(
            self.tail_feed(),
            self.tail_file(self.log_dir / "gateway.log", "gateway"),
            self.tail_file(self.log_dir / "agent.log", "agent"),
            self.status_refresher(),
        )

    async def _parse_historical_feed(self):
        """Parse existing feed file on startup."""
        if not self.feed_path.exists():
            return
        try:
            with open(
                self.feed_path, "r", encoding="utf-8", errors="replace"
            ) as f:
                lines = f.readlines()
                self._feed_position = f.tell()
                for line in lines[-500:]:
                    event = self.parser.parse_feed_event(line)
                    if event:
                        self.events.append(event)
                        if len(self.events) > self.max_events:
                            self.events.pop(0)
        except Exception as e:
            print(f"Error parsing historical feed {self.feed_path}: {e}")

    async def _parse_historical_logs(self):
        for log_file, source in [
            (self.log_dir / "gateway.log", "gateway"),
            (self.log_dir / "agent.log", "agent"),
        ]:
            if not log_file.exists():
                continue
            try:
                with open(
                    log_file, "r", encoding="utf-8", errors="replace"
                ) as f:
                    lines = f.readlines()
                    for line in lines[-500:]:
                        event = self.parser.parse_line(line, source)
                        if event:
                            self.events.append(event)
                            if len(self.events) > self.max_events:
                                self.events.pop(0)
            except Exception as e:
                print(f"Error parsing historical {log_file}: {e}")

    def stop(self):
        self._running = False


tailer = LogTailer()
app = FastAPI(title="Hermes Session Manager")


@app.get("/api/sessions")
async def get_sessions():
    return {
        "sessions": [
            s.to_dict(include_events=False)
            for s in sorted(
                tailer.sessions.values(), key=lambda x: x.start_time, reverse=True
            )
        ],
        "count": len(tailer.sessions),
    }


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str):
    if session_id not in tailer.sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    return tailer.sessions[session_id].to_dict(
        include_events=True, include_tool_calls=True, include_conversation=True
    )


@app.get("/api/sessions/{session_id}/events")
async def get_session_events(session_id: str, limit: int = 100):
    if session_id not in tailer.sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    events = tailer.sessions[session_id].events[-limit:]
    return {
        "session_id": session_id,
        "events": [
            {
                "timestamp": e.timestamp,
                "level": e.level,
                "source": e.source,
                "message": e.message,
                "details": e.details,
                "raw_line": e.raw_line,
            }
            for e in events
        ],
        "count": len(events),
    }


@app.get("/api/sessions/{session_id}/tool_calls")
async def get_session_tool_calls(session_id: str, limit: int = 50):
    if session_id not in tailer.sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    tool_calls = tailer.sessions[session_id].tool_calls[-limit:]
    return {
        "session_id": session_id,
        "tool_calls": [
            {
                "id": tc.id,
                "tool_name": tc.tool_name,
                "arguments": tc.arguments,
                "result": tc.result,
                "duration": tc.duration,
                "is_error": tc.is_error,
                "timestamp": tc.timestamp,
            }
            for tc in tool_calls
        ],
        "count": len(tool_calls),
    }


@app.get("/api/sessions/{session_id}/conversation")
async def get_session_conversation(session_id: str, limit: int = 20):
    if session_id not in tailer.sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    turns = tailer.sessions[session_id].conversation_turns[-limit:]
    return {
        "session_id": session_id,
        "conversation_turns": [ct.to_dict() for ct in turns],
        "count": len(turns),
    }


@app.get("/api/stats")
async def get_stats():
    active_sessions = sum(
        1 for s in tailer.sessions.values() if s.status == "active"
    )
    return {
        "global": tailer.global_stats,
        "active_sessions": active_sessions,
        "total_sessions": len(tailer.sessions),
        "current_session_id": tailer.current_session_id,
        "current_task": tailer.current_task,
        "status": tailer.status,
    }


@app.get("/api/events")
async def get_events(limit: int = 50):
    return {
        "events": [
            {
                "timestamp": e.timestamp,
                "level": e.level,
                "source": e.source,
                "message": e.message,
                "details": e.details,
                "session_id": e.session_id,
                "raw_line": e.raw_line,
            }
            for e in tailer.events[-limit:]
        ],
    }


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    await tailer.add_client(ws)
    try:
        while True:
            try:
                await asyncio.wait_for(ws.receive_text(), timeout=30)
            except asyncio.TimeoutError:
                await ws.send_json({"type": "ping"})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await tailer.remove_client(ws)


@app.on_event("startup")
async def startup():
    asyncio.create_task(tailer.start())


@app.on_event("shutdown")
async def shutdown():
    tailer.stop()


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    return HTMLResponse(content=_load_dashboard_html())
