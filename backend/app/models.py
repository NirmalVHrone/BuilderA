import uuid
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel
from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- tables


class KnowledgeBase(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    name: str
    description: str = ""
    refresh_hours: int = 0  # >0: re-fetch URL sources this often
    plugin_id: Optional[str] = Field(default=None, index=True)  # set when installed by a plugin
    created_at: datetime = Field(default_factory=now)


class KnowledgeSource(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    kb_id: str = Field(index=True, foreign_key="knowledgebase.id")
    type: str  # file | url | text
    name: str
    uri: str = ""  # stored file path or URL
    status: str = "processing"  # processing | ready | error
    error: str = ""
    chunk_count: int = 0
    options: dict = Field(default_factory=dict, sa_column=Column(JSON))  # url: {"crawl": true, "max_pages": 25, "path_prefix": "/docs/"}
    synced_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=now)


class Tool(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    name: str
    description: str = ""
    type: str  # builtin | http | mcp
    builtin_key: str = ""
    # http: {method, url, headers: {k: v}, params: [{name, type, description, required, location}]}
    # mcp:  {transport, command, args, env, url, headers, enabled_tools, discovered: [{name, description, input_schema}], error}
    config: dict = Field(default_factory=dict, sa_column=Column(JSON))
    plugin_id: Optional[str] = Field(default=None, index=True)  # set when installed by a plugin
    created_at: datetime = Field(default_factory=now)


class Skill(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    name: str
    description: str = ""
    type: str  # instructions | subagent
    instructions: str = ""  # markdown playbook, or the sub-agent's system prompt
    provider: str = ""  # subagent only; empty = inherit from parent agent
    model: str = ""
    tool_ids: list = Field(default_factory=list, sa_column=Column(JSON))
    kb_ids: list = Field(default_factory=list, sa_column=Column(JSON))
    plugin_id: Optional[str] = Field(default=None, index=True)  # set when installed by a plugin
    created_at: datetime = Field(default_factory=now)


class Agent(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    name: str
    description: str = ""
    system_prompt: str = ""
    provider: str = "anthropic"
    model: str = ""
    kb_ids: list = Field(default_factory=list, sa_column=Column(JSON))
    skill_ids: list = Field(default_factory=list, sa_column=Column(JSON))
    tool_ids: list = Field(default_factory=list, sa_column=Column(JSON))
    # {"approval_tools": [glob], "approval_http_methods": [...], "pii": [types], "pii_strategy": "redact",
    #  "max_tool_calls": n, "max_model_calls": n, "blocked_topics": [...], "blocked_message": "..."}
    guardrails: dict = Field(default_factory=dict, sa_column=Column(JSON))
    memory: bool = False  # long-term memory across conversations
    response_schema: dict = Field(default_factory=dict, sa_column=Column(JSON))  # JSON Schema for structured answers
    plugin_id: Optional[str] = Field(default=None, index=True)  # set when installed by a plugin
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)


class Plugin(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    name: str = Field(index=True)
    version: str = "0.1.0"
    description: str = ""
    author: str = ""
    enabled: bool = True
    requires_env: list = Field(default_factory=list, sa_column=Column(JSON))
    # summary of what the plugin installed: {"knowledge_bases": n, "tools": n, "skills": n, "agents": n}
    contents: dict = Field(default_factory=dict, sa_column=Column(JSON))
    source: str = ""  # "file", "url:<url>", "git:<url>", "path:<dir>", "upload", "example:<name>"
    format: str = "json"  # json | folder | claude (a Claude Code plugin folder)
    root_dir: str = ""  # folder plugins: installed copy of the plugin's files (${PLUGIN_ROOT})
    installed_at: datetime = Field(default_factory=now)


class Run(SQLModel, table=True):
    """One agent run (a chat message, eval case, API call or trigger) with its trace."""

    id: str = Field(default_factory=new_id, primary_key=True)
    agent_id: str = Field(index=True)  # "__builder__" for the Builder Assistant
    conversation_id: str = Field(default="", index=True)
    kind: str = "chat"  # chat | builder | eval | api | trigger | workflow
    status: str = "running"  # running | ok | error
    provider: str = ""
    model: str = ""
    input: str = ""
    output: str = ""
    error: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Optional[float] = None
    duration_ms: int = 0
    steps: list = Field(default_factory=list, sa_column=Column(JSON))
    started_at: datetime = Field(default_factory=now, index=True)


class AgentVersion(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    agent_id: str = Field(index=True)
    version: int
    snapshot: dict = Field(default_factory=dict, sa_column=Column(JSON))
    note: str = ""
    created_at: datetime = Field(default_factory=now)


class EvalCase(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    agent_id: str = Field(index=True)
    input: str
    expected: str = ""  # text to look for, a regex, or grading criteria for the judge
    check: str = "judge"  # contains | not_contains | regex | judge
    created_at: datetime = Field(default_factory=now)


class EvalRun(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    agent_id: str = Field(index=True)
    agent_version: int = 0
    status: str = "running"  # running | done | error
    passed: int = 0
    total: int = 0
    cost_usd: Optional[float] = None
    results: list = Field(default_factory=list, sa_column=Column(JSON))
    error: str = ""
    started_at: datetime = Field(default_factory=now)
    finished_at: Optional[datetime] = None


class User(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    email: str = Field(index=True, unique=True)
    name: str = ""
    role: str = "editor"  # admin | editor | viewer
    password_hash: str
    created_at: datetime = Field(default_factory=now)
    last_login_at: Optional[datetime] = None


class AuthSession(SQLModel, table=True):
    token_hash: str = Field(primary_key=True)
    user_id: str = Field(index=True)
    expires_at: datetime
    created_at: datetime = Field(default_factory=now)


class Secret(SQLModel, table=True):
    """An encrypted value (API key, token). Exposed to the app as an environment variable of the same name."""

    name: str = Field(primary_key=True)
    value_encrypted: str
    updated_at: datetime = Field(default_factory=now)


class AppSetting(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: dict = Field(default_factory=dict, sa_column=Column(JSON))


class Workflow(SQLModel, table=True):
    """A visual flow of agents, prompts, routers and conditions, run as a LangGraph graph."""

    id: str = Field(default_factory=new_id, primary_key=True)
    name: str
    description: str = ""
    # nodes: [{id, type: input|agent|llm|router|condition|output, label, position: {x, y}, config: {...}}]
    nodes: list = Field(default_factory=list, sa_column=Column(JSON))
    # edges: [{id, source, target, label}]  (label = router route or "true"/"false" after a condition)
    edges: list = Field(default_factory=list, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)


class Memory(SQLModel, table=True):
    """A fact an agent chose to remember across conversations."""

    id: str = Field(default_factory=new_id, primary_key=True)
    agent_id: str = Field(index=True)
    content: str
    conversation_id: str = ""
    created_at: datetime = Field(default_factory=now)


class ApiKey(SQLModel, table=True):
    """Key for the public API, embeddable widget and MCP server. Only a hash of the key is stored."""

    id: str = Field(default_factory=new_id, primary_key=True)
    name: str
    agent_id: str = ""  # "" = all agents
    prefix: str  # first characters, to recognise the key in lists
    key_hash: str = Field(index=True)
    allowed_origins: list = Field(default_factory=list, sa_column=Column(JSON))  # for browser use (widget); [] = any
    rate_limit_per_min: int = 60
    created_at: datetime = Field(default_factory=now)
    last_used_at: Optional[datetime] = None
    revoked: bool = False


class Trigger(SQLModel, table=True):
    """Runs an agent on a schedule or when a webhook is called."""

    id: str = Field(default_factory=new_id, primary_key=True)
    agent_id: str = Field(index=True)
    name: str
    kind: str  # schedule | webhook
    cron: str = ""  # schedule: cron expression, evaluated in `timezone`
    timezone: str = "UTC"
    prompt: str = ""  # message sent to the agent; webhook: {{payload}} and {{field.path}} are filled from the JSON body
    secret: str = ""  # webhook: part of the URL
    deliver_url: str = ""  # optional: POST the result here
    enabled: bool = True
    last_run_at: Optional[datetime] = None
    last_status: str = ""
    last_run_id: str = ""
    next_run_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=now)


class Conversation(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    agent_id: str = Field(index=True)
    channel: str = "ui"  # ui | api | widget | mcp | slack | trigger
    title: str = "New conversation"
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)


# ---------------------------------------------------------------- request schemas

Provider = Literal["anthropic", "openai"]


class KnowledgeBaseIn(BaseModel):
    name: str
    description: str = ""
    refresh_hours: int = 0


class UrlSourceIn(BaseModel):
    url: str
    name: Optional[str] = None
    crawl: bool = False  # follow links on the same site
    max_pages: int = 25
    path_prefix: str = ""  # only follow links under this path (default: the start page's folder)


class TextSourceIn(BaseModel):
    name: str
    text: str


class HttpParam(BaseModel):
    name: str
    type: Literal["string", "number", "integer", "boolean"] = "string"
    description: str = ""
    required: bool = True
    location: Literal["query", "path", "body", "header"] = "query"


class HttpToolConfig(BaseModel):
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    url: str
    headers: dict[str, str] = {}
    params: list[HttpParam] = []


class McpConfig(BaseModel):
    transport: Literal["stdio", "streamable_http", "sse"] = "stdio"
    command: str = ""  # stdio: e.g. "npx"
    args: list[str] = []  # stdio: e.g. ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"]
    env: dict[str, str] = {}  # stdio: extra env vars (values may use ${ENV_VAR})
    url: str = ""  # http/sse
    headers: dict[str, str] = {}  # http/sse (values may use ${ENV_VAR})
    enabled_tools: list[str] = []  # empty = expose every tool the server offers


class McpToolIn(BaseModel):
    name: str
    description: str = ""
    config: McpConfig


class ToolIn(BaseModel):
    name: str
    description: str
    config: HttpToolConfig


class SkillIn(BaseModel):
    name: str
    description: str = ""
    type: Literal["instructions", "subagent"]
    instructions: str = ""
    provider: str = ""
    model: str = ""
    tool_ids: list[str] = []
    kb_ids: list[str] = []


class AgentIn(BaseModel):
    name: str
    description: str = ""
    system_prompt: str = ""
    provider: Provider = "anthropic"
    model: str = ""
    kb_ids: list[str] = []
    skill_ids: list[str] = []
    tool_ids: list[str] = []
    guardrails: dict[str, Any] = {}
    memory: bool = False
    response_schema: dict[str, Any] = {}


class ChatIn(BaseModel):
    message: str
    conversation_id: Optional[str] = None


class ToolTestIn(BaseModel):
    args: dict[str, Any] = {}
    mcp_tool: Optional[str] = None  # which server tool to call, for MCP tools
