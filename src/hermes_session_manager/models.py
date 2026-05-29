"""Data models for Hermes Session Manager."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Event:
    """A single parsed log event."""

    timestamp: str
    level: str
    source: str
    message: str
    details: dict = field(default_factory=dict)
    session_id: Optional[str] = None
    raw_line: str = ""


@dataclass
class ToolCall:
    """A tool invocation with arguments and result."""

    id: str
    tool_name: str
    arguments: dict = field(default_factory=dict)
    result: str = ""
    duration: float = 0.0
    is_error: bool = False
    timestamp: str = ""
    session_id: Optional[str] = None


@dataclass
class ConversationTurn:
    """One user-assistant exchange."""

    id: str
    user_message: str = ""
    assistant_response: str = ""
    model: str = ""
    api_calls: int = 0
    tool_turns: int = 0
    response_length: int = 0
    start_time: str = ""
    end_time: Optional[str] = None
    finish_reason: str = ""
    token_counts: dict = field(default_factory=dict)
    status: str = "in_progress"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_message": self.user_message,
            "assistant_response": self.assistant_response,
            "model": self.model,
            "api_calls": self.api_calls,
            "tool_turns": self.tool_turns,
            "response_length": self.response_length,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "finish_reason": self.finish_reason,
            "token_counts": self.token_counts,
            "status": self.status,
        }


@dataclass
class Session:
    """A Hermes conversation session."""

    id: str
    platform: str = "unknown"
    status: str = "active"
    task: str = ""
    start_time: str = ""
    end_time: Optional[str] = None
    last_activity: str = ""
    stats: dict = field(
        default_factory=lambda: {
            "messages": 0,
            "tool_calls": 0,
            "file_ops": 0,
            "api_calls": 0,
            "errors": 0,
            "subagents": 0,
        }
    )
    events: list = field(default_factory=list)
    tool_calls: list = field(default_factory=list)
    conversation_turns: list = field(default_factory=list)
    current_model: str = ""
    total_latency: float = 0.0

    def to_dict(
        self,
        include_events: bool = False,
        include_tool_calls: bool = False,
        include_conversation: bool = False,
    ) -> dict:
        d = {
            "id": self.id,
            "platform": self.platform,
            "status": self.status,
            "task": self.task,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "last_activity": self.last_activity,
            "stats": self.stats,
            "current_model": self.current_model,
            "total_latency": self.total_latency,
            "event_count": len(self.events),
            "tool_call_count": len(self.tool_calls),
            "conversation_turn_count": len(self.conversation_turns),
        }
        if include_events:
            d["events"] = [
                {
                    "timestamp": e.timestamp,
                    "level": e.level,
                    "source": e.source,
                    "message": e.message,
                    "details": e.details,
                    "raw_line": e.raw_line,
                }
                for e in self.events[-100:]
            ]
        if include_tool_calls:
            d["tool_calls"] = [
                {
                    "id": tc.id,
                    "tool_name": tc.tool_name,
                    "arguments": tc.arguments,
                    "result": tc.result,
                    "duration": tc.duration,
                    "is_error": tc.is_error,
                    "timestamp": tc.timestamp,
                }
                for tc in self.tool_calls[-50:]
            ]
        if include_conversation:
            d["conversation_turns"] = [
                ct.to_dict() for ct in self.conversation_turns[-20:]
            ]
        return d
