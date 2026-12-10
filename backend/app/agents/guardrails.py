"""Per-agent guardrails, built from LangChain agent middleware.

`Agent.guardrails` (all keys optional):
    approval_tools:        ["delete_*", "github__*"]   tool-name globs that need the user's approval before running
    approval_http_methods: ["POST", "DELETE"]          HTTP tools using these methods need approval
    pii:                   ["email", "credit_card", "ip", "phone"]   personal data to protect
    pii_strategy:          "redact" | "mask" | "hash" | "block"      (default "redact")
    pii_tool_results:      true                         also apply to tool results (default: user input only)
    max_tool_calls:        10                           tool calls allowed per message
    max_model_calls:       15                           model calls allowed per message
    blocked_topics:        ["salary of", "legal advice"] the agent refuses messages containing these phrases
    blocked_message:       "I can't help with that."
"""

import fnmatch
from typing import Any

from langchain.agents.middleware import (
    AgentMiddleware,
    HumanInTheLoopMiddleware,
    ModelCallLimitMiddleware,
    PIIMiddleware,
    ToolCallLimitMiddleware,
    hook_config,
)
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool

from .builder import message_text

PII_TYPES = ("email", "credit_card", "ip", "mac_address", "url", "phone")
PHONE_REGEX = r"(?<![\w@])\+?\d(?:[\s().-]{0,2}\d){8,14}(?!\w)"  # 9-15 digits with spaces / dots / dashes / brackets
DEFAULT_BLOCKED_MESSAGE = "Sorry, I can't help with that topic."


class TopicBlocker(AgentMiddleware):
    """Answers with a fixed message, without calling the model, when the user's message mentions a blocked topic."""

    def __init__(self, topics: list[str], message: str):
        super().__init__()
        self.topics = [t.strip().lower() for t in topics if t.strip()]
        self.message = message or DEFAULT_BLOCKED_MESSAGE

    @hook_config(can_jump_to=["end"])
    def before_model(self, state, runtime) -> dict[str, Any] | None:
        msgs = state.get("messages") or []
        if not msgs or getattr(msgs[-1], "type", "") != "human":
            return None  # only check fresh user input, not tool loops
        text = message_text(msgs[-1]).lower()
        if any(t in text for t in self.topics):
            return {"messages": [AIMessage(self.message)], "jump_to": "end"}
        return None


def approval_tool_names(guardrails: dict, tools: list[BaseTool]) -> list[str]:
    globs = [g for g in guardrails.get("approval_tools") or [] if g.strip()]
    methods = {m.upper() for m in guardrails.get("approval_http_methods") or []}
    names = []
    for t in tools:
        meta = t.metadata or {}
        if any(fnmatch.fnmatch(t.name, g) for g in globs) or (meta.get("http_method", "").upper() in methods):
            names.append(t.name)
    return names


def build_middleware(guardrails: dict, tools: list[BaseTool]) -> list[AgentMiddleware]:
    g = guardrails or {}
    out: list[AgentMiddleware] = []
    if g.get("blocked_topics"):
        out.append(TopicBlocker(g["blocked_topics"], g.get("blocked_message", "")))
    strategy = g.get("pii_strategy") or "redact"
    for kind in g.get("pii") or []:
        if kind not in PII_TYPES:
            continue
        kwargs: dict[str, Any] = {"strategy": strategy, "apply_to_input": True, "apply_to_tool_results": bool(g.get("pii_tool_results"))}
        if kind == "phone":
            kwargs["detector"] = PHONE_REGEX
        out.append(PIIMiddleware(kind, **kwargs))
    if g.get("max_tool_calls"):
        out.append(ToolCallLimitMiddleware(run_limit=int(g["max_tool_calls"]), exit_behavior="continue"))
    if g.get("max_model_calls"):
        out.append(ModelCallLimitMiddleware(run_limit=int(g["max_model_calls"]), exit_behavior="end"))
    names = approval_tool_names(g, tools)
    if names:
        out.append(HumanInTheLoopMiddleware(
            interrupt_on={n: {"allowed_decisions": ["approve", "edit", "reject"]} for n in names},
            description_prefix="The agent wants to run this tool",
        ))
    return out
