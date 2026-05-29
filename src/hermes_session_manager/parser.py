"""Log parsing for Hermes Session Manager."""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from .models import ConversationTurn, Event, Session, ToolCall


class LogParser:
    """Parse Hermes log lines into structured events."""

    def __init__(self, tailer):
        self.tailer = tailer

    def _extract_json_from_line(self, line: str) -> Optional[dict]:
        brace_idx = line.rfind("{")
        if brace_idx == -1:
            return None
        try:
            return json.loads(line[brace_idx:])
        except json.JSONDecodeError:
            return None

    def parse_feed_event(self, line: str) -> Optional[Event]:
        """Parse a JSON-lines feed event."""
        line = line.strip()
        if not line:
            return None
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            return None

        event_type = data.get("type", "unknown")
        session_id = data.get("session_id", "unknown")
        ts = datetime.fromtimestamp(data.get("timestamp", time.time())).strftime(
            "%H:%M:%S"
        )
        details = {}
        message = f"[{event_type}]"
        level = "info"

        session = self.tailer._get_or_create_session(
            session_id, data.get("platform", "unknown")
        )
        session.last_activity = ts
        self.tailer.current_session_id = session_id

        if event_type == "prompt":
            level = "prompt"
            content = data.get("content", "")
            message = f"User prompt ({len(content)} chars)"
            details["full_prompt"] = content
            details["model"] = data.get("model", "")

            self.tailer.current_task = content[:200] if content else "Idle"
            self.tailer.status = "working"
            self.tailer._last_activity = time.time()
            self.tailer.global_stats["messages"] += 1
            session.status = "active"
            session.task = self.tailer.current_task
            session.stats["messages"] += 1
            session.current_model = data.get("model", "")

            turn_num = self.tailer._conversation_turn_counter.get(session_id, 0) + 1
            self.tailer._conversation_turn_counter[session_id] = turn_num
            self.tailer._current_conversation_turn = ConversationTurn(
                id=f"turn_{turn_num}_{uuid.uuid4().hex[:6]}",
                user_message=content,
                model=session.current_model or "",
                start_time=ts,
                status="in_progress",
            )
            session.conversation_turns.append(self.tailer._current_conversation_turn)

        elif event_type == "response":
            level = "response"
            content = data.get("content", "")
            message = f"Assistant response ({len(content)} chars)"
            details["full_response"] = content
            details["model"] = data.get("model", "")
            details["api_calls"] = data.get("api_calls", 0)
            details["tool_turns"] = data.get("tool_turns", 0)

            if self.tailer._current_conversation_turn:
                self.tailer._current_conversation_turn.assistant_response = content
                self.tailer._current_conversation_turn.response_length = len(content)
                self.tailer._current_conversation_turn.model = data.get("model", "")
                self.tailer._current_conversation_turn.api_calls = data.get(
                    "api_calls", 0
                )
                self.tailer._current_conversation_turn.tool_turns = data.get(
                    "tool_turns", 0
                )

        elif event_type == "tool_call":
            level = "tool_call"
            tool_name = data.get("tool_name", "unknown")
            arguments = data.get("arguments", {})
            message = f"Tool call: {tool_name}"
            details["tool"] = tool_name
            details["arguments"] = arguments

            self.tailer.global_stats["tool_calls"] += 1
            self.tailer.status = "working"
            self.tailer._last_activity = time.time()
            session.stats["tool_calls"] += 1

            tc = ToolCall(
                id=f"tc_{len(session.tool_calls)}_{uuid.uuid4().hex[:6]}",
                tool_name=tool_name,
                arguments=arguments,
                timestamp=ts,
                session_id=session_id,
            )
            session.tool_calls.append(tc)
            self.tailer._pending_tool_calls[tc.id] = {
                "name": tool_name,
                "id": tc.id,
            }

        elif event_type == "tool_result":
            level = "tool_result_full"
            tool_name = data.get("tool_name", "unknown")
            result = data.get("result", "")
            duration = data.get("duration", 0.0)
            is_error = data.get("is_error", False)
            message = f"Tool result: {tool_name} ({len(result)} chars)"
            details["tool"] = tool_name
            details["full_result"] = result
            details["duration"] = duration
            details["is_error"] = is_error

            for tc in reversed(session.tool_calls):
                if tc.tool_name == tool_name and not tc.result:
                    tc.result = result
                    tc.duration = duration
                    tc.is_error = is_error
                    break

        elif event_type == "api_call":
            level = "api_call"
            model = data.get("model", "")
            tokens_in = data.get("tokens_in", 0)
            tokens_out = data.get("tokens_out", 0)
            tokens_total = data.get("tokens_total", 0)
            latency = data.get("latency", 0.0)
            cache_hit = data.get("cache_hit", 0)
            cache_total = data.get("cache_total", 0)

            message = (
                f"API call: {model} in={tokens_in} out={tokens_out} total={tokens_total}"
            )
            details["model"] = model
            details["tokens_in"] = tokens_in
            details["tokens_out"] = tokens_out
            details["tokens_total"] = tokens_total
            details["latency"] = f"{latency}s"
            if cache_total:
                details["cache_hit"] = cache_hit
                details["cache_total"] = cache_total

            self.tailer.global_stats["api_calls"] += 1
            self.tailer._last_activity = time.time()
            session.stats["api_calls"] += 1
            session.total_latency += latency
            session.current_model = model

            if self.tailer._current_conversation_turn:
                self.tailer._current_conversation_turn.token_counts["in"] = (
                    self.tailer._current_conversation_turn.token_counts.get("in", 0)
                    + tokens_in
                )
                self.tailer._current_conversation_turn.token_counts["out"] = (
                    self.tailer._current_conversation_turn.token_counts.get("out", 0)
                    + tokens_out
                )
                self.tailer._current_conversation_turn.token_counts["total"] = (
                    self.tailer._current_conversation_turn.token_counts.get("total", 0)
                    + tokens_total
                )

        elif event_type == "turn_end":
            level = "info"
            finish_reason = data.get("finish_reason", "")
            api_calls = data.get("api_calls", 0)
            tool_turns = data.get("tool_turns", 0)
            response_length = data.get("response_length", 0)
            message = f"Turn ended: {finish_reason}"
            details["finish_reason"] = finish_reason
            details["api_calls"] = api_calls
            details["tool_turns"] = tool_turns
            details["response_length"] = response_length

            session.status = "ended"
            session.end_time = ts
            self.tailer.current_task = "Idle"

            if self.tailer._current_conversation_turn:
                turn = self.tailer._current_conversation_turn
                turn.finish_reason = finish_reason
                turn.api_calls = api_calls
                turn.tool_turns = tool_turns
                turn.response_length = response_length
                turn.end_time = ts
                turn.status = "completed"
                self.tailer._current_conversation_turn = None

        event = Event(
            timestamp=ts,
            level=level,
            source="feed",
            message=message,
            details=details,
            session_id=session_id,
            raw_line=line,
        )

        if session_id in self.tailer.sessions:
            self.tailer.sessions[session_id].events.append(event)
            if len(self.tailer.sessions[session_id].events) > self.tailer.max_events:
                self.tailer.sessions[session_id].events.pop(0)

        return event

    def parse_line(self, line: str, source: str) -> Optional[Event]:
        """Parse a plain text log line (legacy fallback)."""
        line = line.strip()
        if not line:
            return None

        ts = datetime.now().strftime("%H:%M:%S")
        level = "info"
        details = {}
        session_id = None
        raw_line = line

        session_match = re.search(r"session[=:](\S+)", line)
        if session_match:
            session_id = session_match.group(1)

        if "ERROR" in line or "CRITICAL" in line:
            level = "error"
            self.tailer.global_stats["errors"] += 1
            self.tailer.status = "error"
        elif "WARNING" in line:
            level = "warning"

        if "conversation turn:" in line or "Turn started" in line:
            match = re.search(r"msg='([^']+)'", line)
            msg_match = re.search(r"message[=:]'([^']+)'", line)
            task_text = ""
            if match:
                task_text = match.group(1)
            elif msg_match:
                task_text = msg_match.group(1)

            if task_text:
                self.tailer.current_task = task_text[:200]
                self.tailer.status = "working"
                self.tailer._last_activity = time.time()

            self.tailer.global_stats["messages"] += 1
            level = "telegram"

            if session_id:
                session = self.tailer._get_or_create_session(session_id, "telegram")
                session.status = "active"
                session.task = self.tailer.current_task
                session.last_activity = ts
                session.stats["messages"] += 1
                self.tailer.current_session_id = session_id

        elif "Turn ended:" in line or "conversation ended" in line.lower():
            level = "info"
            if session_id and session_id in self.tailer.sessions:
                session = self.tailer.sessions[session_id]
                session.status = "ended"
                session.end_time = ts
            elif (
                self.tailer.current_session_id
                and self.tailer.current_session_id in self.tailer.sessions
            ):
                self.tailer.sessions[self.tailer.current_session_id].status = "ended"
                self.tailer.sessions[self.tailer.current_session_id].end_time = ts
            self.tailer.current_task = "Idle"

        elif "API call" in line or ("model=" in line and "latency" in line):
            level = "api_call"
            self.tailer.global_stats["api_calls"] += 1
            self.tailer._last_activity = time.time()
            match = re.search(r"model=(\S+)", line)
            lat_match = re.search(r"latency[=:]([\d.]+)s", line)
            in_match = re.search(r"\bin=(\d+)", line)
            out_match = re.search(r"\bout=(\d+)", line)
            total_match = re.search(r"\btotal=(\d+)", line)
            cache_match = re.search(r"cache=(\d+)/(\d+)", line)
            if match:
                details["model"] = match.group(1)
                if self.tailer.current_session_id:
                    self.tailer.sessions[
                        self.tailer.current_session_id
                    ].current_model = match.group(1)
            if lat_match:
                details["latency"] = lat_match.group(1) + "s"
                if self.tailer.current_session_id:
                    self.tailer.sessions[
                        self.tailer.current_session_id
                    ].total_latency += float(lat_match.group(1))
            if in_match:
                details["tokens_in"] = int(in_match.group(1))
            if out_match:
                details["tokens_out"] = int(out_match.group(1))
            if total_match:
                details["tokens_total"] = int(total_match.group(1))
            if cache_match:
                details["cache_hit"] = cache_match.group(1)
                details["cache_total"] = cache_match.group(2)
            if self.tailer.current_session_id:
                self.tailer.sessions[self.tailer.current_session_id].stats[
                    "api_calls"
                ] += 1
                self.tailer.sessions[self.tailer.current_session_id].last_activity = ts

        elif "tool_executor:" in line and (
            "completed" in line or "failed" in line or "returned error" in line
        ):
            completed_match = re.search(
                r"tool (\w+) completed \(([\d.]+)s, (\d+) chars\)", line
            )
            failed_match = re.search(r"tool (\w+) failed \(([\d.]+)s\): (.+)", line)
            error_match = re.search(
                r"Tool (\w+) returned error \(([\d.]+)s\): (.+)", line
            )

            tool_name = None
            duration = 0.0
            result = ""
            is_error = False

            if completed_match:
                tool_name = completed_match.group(1)
                duration = float(completed_match.group(2))
                result = f"Completed ({completed_match.group(3)} chars)"
                level = "tool_result"
            elif failed_match:
                tool_name = failed_match.group(1)
                duration = float(failed_match.group(2))
                result = failed_match.group(3)
                is_error = True
                level = "error"
            elif error_match:
                tool_name = error_match.group(1)
                duration = float(error_match.group(2))
                result = error_match.group(3)
                is_error = True
                level = "error"

            if tool_name:
                details["tool"] = tool_name
                details["duration"] = f"{duration}s"
                details["result"] = result[:200]
                if is_error:
                    details["error"] = True

        elif any(x in line for x in ["read_file", "write_file", "patch", "search_files"]):
            level = "file_op"
            self.tailer.global_stats["file_ops"] += 1
            self.tailer._last_activity = time.time()
            for op in ["read_file", "write_file", "patch", "search_files"]:
                if op in line:
                    details["operation"] = op
                    break
            json_data = self._extract_json_from_line(line)
            if json_data and isinstance(json_data, dict):
                if "path" in json_data:
                    details["path"] = json_data["path"]
                details["arguments"] = json_data
            if self.tailer.current_session_id:
                self.tailer.sessions[self.tailer.current_session_id].stats[
                    "file_ops"
                ] += 1
                self.tailer.sessions[self.tailer.current_session_id].last_activity = ts

        elif "terminal_tool:" in line or "terminal command" in line.lower():
            level = "terminal"
            self.tailer.status = "working"
            self.tailer._last_activity = time.time()
            match = re.search(r"command[=: ]+(.+?)(?:\s|$)", line)
            if match:
                details["command"] = match.group(1)[:100]
            json_data = self._extract_json_from_line(line)
            if json_data and isinstance(json_data, dict):
                if "command" in json_data:
                    details["command"] = json_data["command"]
                details["arguments"] = json_data
            if self.tailer.current_session_id:
                self.tailer.sessions[self.tailer.current_session_id].last_activity = ts

        event = Event(
            timestamp=ts,
            level=level,
            source=source,
            message=line[:300],
            details=details,
            session_id=session_id or self.tailer.current_session_id,
            raw_line=raw_line,
        )

        if event.session_id and event.session_id in self.tailer.sessions:
            self.tailer.sessions[event.session_id].events.append(event)
            if (
                len(self.tailer.sessions[event.session_id].events)
                > self.tailer.max_events
            ):
                self.tailer.sessions[event.session_id].events.pop(0)

        return event
