"""Deterministic, bounded context assembly from shared UAT memory."""
from __future__ import annotations

import re
from typing import Any

from .api import MemoryAPI


class ContextEngine:
    """Build a project-scoped prompt context without model calls or vector storage.

    Token usage is a conservative character-based estimate (ceil(chars / 4)).
    The caller can replace this estimator with a model tokenizer at integration
    time; the hard character budget remains enforced in this implementation.
    """

    def __init__(self, memory: MemoryAPI) -> None:
        if not isinstance(memory, MemoryAPI):
            raise TypeError("memory must be a MemoryAPI instance")
        self._memory = memory

    @staticmethod
    def estimate_tokens(text: str) -> int:
        return (len(text) + 3) // 4

    @staticmethod
    def _terms(query: str | None) -> set[str]:
        if not query:
            return set()
        return {term.casefold() for term in re.findall(r"[\w-]{2,}", query)}

    @staticmethod
    def _knowledge_score(item: dict[str, Any], terms: set[str], task_id: str | None) -> tuple:
        haystack = (item["title"] + " " + item["content"]).casefold()
        overlap = sum(1 for term in terms if term in haystack)
        task_match = int(task_id is not None and item.get("task_id") == task_id)
        kind_priority = {"decision": 3, "knowledge": 2, "fact": 1}.get(item["kind"], 0)
        confidence = float(item.get("confidence", 1.0))
        return (task_match, overlap, kind_priority, confidence, item.get("created_at", ""))

    def build_context(
        self, project_id: str, *, task_id: str | None = None,
        agent_id: str | None = None, run_id: str | None = None,
        query: str | None = None, max_tokens: int = 2000,
        knowledge_limit: int = 100, event_limit: int = 100,
    ) -> dict[str, Any]:
        """Return bounded, structured context and a ready-to-insert text block.

        Project isolation is enforced by MemoryAPI queries. Task-specific records
        are ranked ahead of project-wide records. Events are newest-first.
        """
        if not isinstance(project_id, str) or not project_id.strip():
            raise ValueError("project_id is required")
        if task_id is not None and (not isinstance(task_id, str) or not task_id.strip()):
            raise ValueError("task_id must be a non-empty string")
        if agent_id is not None and (not isinstance(agent_id, str) or not agent_id.strip()):
            raise ValueError("agent_id must be a non-empty string")
        if run_id is not None and (not isinstance(run_id, str) or not run_id.strip()):
            raise ValueError("run_id must be a non-empty string")
        if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or not 1 <= max_tokens <= 32000:
            raise ValueError("max_tokens must be between 1 and 32000")
        if not isinstance(knowledge_limit, int) or isinstance(knowledge_limit, bool) or not 1 <= knowledge_limit <= 200:
            raise ValueError("knowledge_limit must be between 1 and 200")
        if not isinstance(event_limit, int) or isinstance(event_limit, bool) or not 1 <= event_limit <= 500:
            raise ValueError("event_limit must be between 1 and 500")

        # Fetch task-scoped records independently so a large project-wide history
        # cannot crowd them out before relevance ranking.
        project_knowledge = self._memory.search_knowledge(
            project_id, limit=knowledge_limit
        )
        task_knowledge = (
            self._memory.search_knowledge(
                project_id, task_id=task_id, limit=knowledge_limit
            )
            if task_id is not None else []
        )
        by_id = {
            item["knowledge_id"]: item
            for item in project_knowledge + task_knowledge
        }
        knowledge = list(by_id.values())
        terms = self._terms(query)
        knowledge.sort(
            key=lambda item: self._knowledge_score(item, terms, task_id),
            reverse=True,
        )
        events = self._memory.list_events(project_id, limit=event_limit)
        events.reverse()

        header = [
            "UAT SHARED MEMORY CONTEXT",
            f"project_id: {project_id}",
            f"task_id: {task_id or 'none'}",
            f"agent_id: {agent_id or 'none'}",
            f"run_id: {run_id or 'none'}",
        ]
        sections: list[tuple[str, list[dict[str, Any]]]] = [
            ("KNOWLEDGE", knowledge),
            ("RECENT EVENTS", events),
        ]
        chosen: list[dict[str, Any]] = []
        text_parts = ["\n".join(header)]
        used_chars = len(text_parts[0])
        max_chars = max_tokens * 4
        truncated = False

        for section_name, records in sections:
            section_started = False
            for record in records:
                if section_name == "KNOWLEDGE":
                    line = (
                        f"[{record['kind']}] {record['title']} "
                        f"(id={record['knowledge_id']}, task={record.get('task_id') or 'project'}, "
                        f"confidence={record['confidence']})\n{record['content']}"
                    )
                    record_id = record["knowledge_id"]
                else:
                    line = (
                        f"[event:{record['event_type']}] "
                        f"(id={record['event_id']}, task={record.get('task_id') or 'project'}) "
                        f"{record['payload']}"
                    )
                    record_id = record["event_id"]
                prefix = (
                    f"\n\n{section_name}\n" if not section_started else "\n"
                )
                addition = prefix + line
                if used_chars + len(addition) > max_chars:
                    remaining = max_chars - used_chars
                    if remaining > len(prefix) + 24:
                        text_parts.append(prefix + line[:remaining - len(prefix) - 1] + "…")
                        used_chars = max_chars
                    truncated = True
                    break
                text_parts.append(addition)
                used_chars += len(addition)
                section_started = True
                chosen.append({"type": section_name.lower().replace(" ", "_"), "id": record_id})
            if truncated:
                break

        rendered = "".join(text_parts)
        return {
            "project_id": project_id,
            "task_id": task_id,
            "agent_id": agent_id,
            "run_id": run_id,
            "query": query,
            "max_tokens": max_tokens,
            "estimated_tokens": self.estimate_tokens(rendered),
            "truncated": truncated,
            "included": chosen,
            "text": rendered,
        }
