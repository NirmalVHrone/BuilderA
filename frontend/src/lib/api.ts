export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export type Provider = "anthropic" | "openai";

export interface AppConfig {
  providers: Record<Provider, boolean>;
  default_models: Record<Provider, string>;
  default_provider: Provider;
}

export interface ProviderCheck {
  configured: boolean;
  reachable: boolean;
  error: string;
  model: string;
  model_available: boolean | null;
}

export interface KnowledgeSource {
  id: string;
  kb_id: string;
  type: "file" | "url" | "text" | "notion" | "confluence";
  name: string;
  uri: string;
  status: "processing" | "ready" | "error";
  error: string;
  chunk_count: number;
  options: { crawl?: boolean; max_pages?: number; path_prefix?: string; pages?: number };
  synced_at: string | null;
  created_at: string;
}

export interface SearchHit {
  content: string;
  source: string;
  score: number;
  matched_by?: ("keyword" | "semantic")[];
}

export interface KnowledgeBase {
  id: string;
  name: string;
  description: string;
  refresh_hours: number;
  created_at: string;
  plugin_id: string | null;
  source_count: number;
  chunk_count: number;
  processing: boolean;
  sources?: KnowledgeSource[];
}

export interface HttpParam {
  name: string;
  type: "string" | "number" | "integer" | "boolean";
  description: string;
  required: boolean;
  location: "query" | "path" | "body" | "header";
}

export interface HttpToolConfig {
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  url: string;
  headers: Record<string, string>;
  params: HttpParam[];
}

export interface McpDiscoveredTool {
  name: string;
  description: string;
  input_schema: { properties?: Record<string, { type?: string; description?: string }>; required?: string[] };
}

export interface McpConfig {
  transport: "stdio" | "streamable_http" | "sse";
  command: string;
  args: string[];
  env: Record<string, string>;
  url: string;
  headers: Record<string, string>;
  enabled_tools: string[];
}

export interface Tool {
  id: string;
  name: string;
  description: string;
  type: "builtin" | "http" | "mcp";
  builtin_key: string;
  config: Partial<HttpToolConfig> & Partial<McpConfig> & { discovered?: McpDiscoveredTool[]; error?: string };
  args_schema: Record<string, { type?: string; description?: string }>;
  plugin_id: string | null;
  created_at: string;
}

export interface Skill {
  id: string;
  name: string;
  description: string;
  type: "instructions" | "subagent";
  instructions: string;
  provider: string;
  model: string;
  tool_ids: string[];
  kb_ids: string[];
  plugin_id: string | null;
  created_at: string;
}

export interface RunSummary {
  id: string;
  status: "running" | "ok" | "error";
  duration_ms: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | null;
  model: string;
}

export interface RunStep {
  type: "model" | "tool";
  name: string;
  start_ms: number;
  duration_ms: number;
  depth: number;
  input_tokens?: number;
  output_tokens?: number;
  cost_usd?: number | null;
  input_preview?: string;
  output_preview?: string;
  tool_calls?: string[];
  agent?: string;
  error?: string;
}

export interface Run extends RunSummary {
  agent_id: string;
  agent_name: string;
  conversation_id: string;
  kind: string;
  provider: string;
  input: string;
  output: string;
  error: string;
  started_at: string;
  step_count?: number;
  steps?: RunStep[];
}

export interface AgentVersion {
  version: number;
  note: string;
  created_at: string;
  snapshot: Record<string, unknown>;
  changes_vs_current: { field: string; before: unknown; after: unknown }[];
}

export type EvalCheck = "contains" | "not_contains" | "regex" | "judge";
export interface EvalCase {
  id: string;
  agent_id: string;
  input: string;
  expected: string;
  check: EvalCheck;
}
export interface EvalResult {
  case_id: string;
  input: string;
  check: EvalCheck;
  expected: string;
  output: string;
  passed: boolean;
  reason: string;
  run_id: string;
  duration_ms: number;
  cost_usd: number | null;
}
export interface EvalRun {
  id: string;
  agent_id: string;
  agent_version: number;
  status: "running" | "done" | "error";
  passed: number;
  total: number;
  cost_usd: number | null;
  results: EvalResult[];
  error: string;
  started_at: string;
  finished_at: string | null;
}

export interface WorkflowNode {
  id: string;
  type: "input" | "agent" | "llm" | "router" | "condition" | "output";
  label: string;
  position: { x: number; y: number };
  config: Record<string, unknown>;
}
export interface WorkflowEdge {
  id: string;
  source: string;
  target: string;
  label?: string;
}
export interface Workflow {
  id: string;
  name: string;
  description: string;
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  problems?: string[];
  updated_at: string;
}
export type WorkflowEvent =
  | { event: "node"; data: { node_id: string; name: string; node_type: string; output_preview: string; error: string; duration_ms: number; run_id?: string } }
  | { event: "result"; data: { output: string; run_id: string } }
  | { event: "error"; data: { message: string } }
  | { event: "done"; data: Record<string, never> };

export type Role = "admin" | "editor" | "viewer";
export interface User {
  id: string;
  email: string;
  name: string;
  role: Role;
  created_at: string;
  last_login_at: string | null;
  token?: string;
}
export interface SecretInfo {
  name: string;
  stored: boolean;
  updated_at: string | null;
  from_env_file: boolean;
}

export interface ApiKey {
  id: string;
  name: string;
  agent_id: string;
  prefix: string;
  allowed_origins: string[];
  rate_limit_per_min: number;
  created_at: string;
  last_used_at: string | null;
  key?: string; // only right after creation
}

export interface Trigger {
  id: string;
  agent_id: string;
  name: string;
  kind: "schedule" | "webhook";
  cron: string;
  timezone: string;
  prompt: string;
  secret: string;
  deliver_url: string;
  enabled: boolean;
  last_run_at: string | null;
  last_status: string;
  last_run_id: string;
  next_run_at: string | null;
}

export type TriggerInput = Pick<Trigger, "name" | "kind" | "cron" | "timezone" | "prompt" | "deliver_url" | "enabled">;

export interface Agent {
  id: string;
  name: string;
  description: string;
  system_prompt: string;
  provider: Provider;
  model: string;
  effective_model: string;
  kb_ids: string[];
  skill_ids: string[];
  tool_ids: string[];
  plugin_id: string | null;
  guardrails: Record<string, unknown>;
  memory: boolean;
  response_schema: Record<string, unknown>;
  version?: number;
  created_at: string;
  updated_at: string;
}

export interface Conversation {
  id: string;
  agent_id: string;
  title: string;
  updated_at: string;
}

export interface ToolCall {
  id: string;
  name: string;
  args: Record<string, unknown>;
  result?: string;
}

export type TranscriptMessage =
  | { role: "user"; content: string }
  | { role: "assistant"; content: string; tool_calls: ToolCall[] }
  | { role: "tool"; name: string; tool_call_id: string; content: string };

export interface Plugin {
  id: string;
  name: string;
  version: string;
  description: string;
  author: string;
  enabled: boolean;
  source: string;
  format: "json" | "folder" | "claude";
  root_dir: string;
  installed_at: string;
  requires_env: { name: string; set: boolean }[];
  contents: { knowledge_bases: number; tools: number; skills: number; agents: number };
  items?: {
    knowledge_bases: { id: string; name: string }[];
    tools: { id: string; name: string; type: string }[];
    skills: { id: string; name: string; type: string }[];
    agents: { id: string; name: string }[];
  };
}

export interface PluginPreview {
  name: string;
  version: string;
  description: string;
  author: string;
  homepage: string;
  already_installed: { id: string; version: string } | null;
  knowledge_bases: { name: string; sources: number; urls: number; bytes: number }[];
  tools: { name: string; type: string; detail: string }[];
  builtin_tools: string[];
  skills: { name: string; type: string }[];
  agents: { name: string; provider: string; model: string }[];
  requires_env: { name: string; set: boolean }[];
  warnings: string[];
  format: "json" | "folder" | "claude";
  notes: string[];
  files?: string[];
}

/** Where a plugin comes from. `upload` is the id returned by uploadPluginZip. */
export type PluginSource =
  | { manifest: Record<string, unknown> }
  | { url: string }
  | { example: string }
  | { upload: string }
  | { git: { url: string; ref?: string; subdir?: string } }
  | { path: string };

export interface PluginExportInput {
  name: string;
  version: string;
  description: string;
  author: string;
  agent_ids: string[];
  kb_ids: string[];
  skill_ids: string[];
  tool_ids: string[];
}

// ---------------------------------------------------------------- session token (when login is turned on)

const TOKEN_KEY = "ab_token";
export const AUTH_REQUIRED = "auth-required";

export function getToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) ?? "";
  } catch {
    return "";
  }
}

export function setToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {}
}

function authHeaders(): Record<string, string> {
  const t = getToken();
  return t ? { Authorization: `Bearer ${t}` } : {};
}

/** Append the session token to a URL used in a plain link (e.g. a file download). */
export function withToken(url: string): string {
  const t = getToken();
  return t ? `${url}${url.includes("?") ? "&" : "?"}token=${encodeURIComponent(t)}` : url;
}

function onUnauthorized(res: Response) {
  if (res.status === 401 && typeof window !== "undefined") window.dispatchEvent(new Event(AUTH_REQUIRED));
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const isForm = init?.body instanceof FormData;
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: isForm ? { ...authHeaders(), ...init?.headers } : { "Content-Type": "application/json", ...authHeaders(), ...init?.headers },
  });
  onUnauthorized(res);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new Error(detail);
  }
  return res.json();
}

const json = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  config: () => request<AppConfig>("/api/config"),
  checkProviders: (force = false) => request<Record<Provider, ProviderCheck>>(`/api/providers/check${force ? "?force=true" : ""}`),

  // knowledge
  listKbs: () => request<KnowledgeBase[]>("/api/knowledge-bases"),
  getKb: (id: string) => request<KnowledgeBase>(`/api/knowledge-bases/${id}`),
  createKb: (b: { name: string; description: string }) => request<KnowledgeBase>("/api/knowledge-bases", json("POST", b)),
  updateKb: (id: string, b: { name: string; description: string; refresh_hours?: number }) => request<KnowledgeBase>(`/api/knowledge-bases/${id}`, json("PUT", b)),
  searchStatus: () => request<{ enabled: boolean; model: string; error: string }>("/api/knowledge-bases-status"),
  deleteKb: (id: string) => request(`/api/knowledge-bases/${id}`, json("DELETE")),
  uploadFiles: (id: string, files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return request<KnowledgeSource[]>(`/api/knowledge-bases/${id}/sources/files`, { method: "POST", body: fd });
  },
  addUrl: (id: string, url: string, crawl?: { max_pages: number; path_prefix?: string }) =>
    request<KnowledgeSource>(`/api/knowledge-bases/${id}/sources/url`, json("POST", { url, ...(crawl ? { crawl: true, ...crawl } : {}) })),
  addConnector: (id: string, b: { type: "notion" | "confluence"; ref: string; include_children?: boolean }) =>
    request<KnowledgeSource>(`/api/knowledge-bases/${id}/sources/connector`, json("POST", b)),
  addText: (id: string, name: string, text: string) => request<KnowledgeSource>(`/api/knowledge-bases/${id}/sources/text`, json("POST", { name, text })),
  reindexSource: (kbId: string, sid: string) => request(`/api/knowledge-bases/${kbId}/sources/${sid}/reindex`, json("POST")),
  deleteSource: (kbId: string, sid: string) => request(`/api/knowledge-bases/${kbId}/sources/${sid}`, json("DELETE")),
  searchKb: (id: string, query: string, mode: "hybrid" | "keyword" | "semantic" = "hybrid") =>
    request<SearchHit[]>(`/api/knowledge-bases/${id}/search`, json("POST", { query, top_k: 5, mode })),

  // tools
  listTools: () => request<Tool[]>("/api/tools"),
  createTool: (b: { name: string; description: string; config: HttpToolConfig }) => request<Tool>("/api/tools", json("POST", b)),
  updateTool: (id: string, b: { name: string; description: string; config: HttpToolConfig }) => request<Tool>(`/api/tools/${id}`, json("PUT", b)),
  deleteTool: (id: string) => request(`/api/tools/${id}`, json("DELETE")),
  testTool: (id: string, args: Record<string, unknown>, mcpTool?: string) =>
    request<{ result: string }>(`/api/tools/${id}/test`, json("POST", { args, mcp_tool: mcpTool })),
  createMcpTool: (b: { name: string; description: string; config: McpConfig }) => request<Tool>("/api/tools/mcp", json("POST", b)),
  updateMcpTool: (id: string, b: { name: string; description: string; config: McpConfig }) => request<Tool>(`/api/tools/mcp/${id}`, json("PUT", b)),
  discoverMcpTools: (id: string) => request<Tool>(`/api/tools/${id}/discover`, json("POST")),

  // skills
  listSkills: () => request<Skill[]>("/api/skills"),
  createSkill: (b: Omit<Skill, "id" | "created_at" | "plugin_id">) => request<Skill>("/api/skills", json("POST", b)),
  updateSkill: (id: string, b: Omit<Skill, "id" | "created_at" | "plugin_id">) => request<Skill>(`/api/skills/${id}`, json("PUT", b)),
  deleteSkill: (id: string) => request(`/api/skills/${id}`, json("DELETE")),

  // plugins
  listPlugins: () => request<Plugin[]>("/api/plugins"),
  getPlugin: (id: string) => request<Plugin>(`/api/plugins/${id}`),
  listPluginExamples: () => request<{ id: string; name: string; description: string; version: string; format: string }[]>("/api/plugins/examples"),
  uploadPluginZip: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ upload: string }>("/api/plugins/upload", { method: "POST", body: fd });
  },
  /** Convert a JSON plugin into a plugin-folder .zip (returned as a Blob). */
  packPlugin: async (manifest: Record<string, unknown>) => {
    const res = await fetch(`${API_URL}/api/plugins/pack`, { method: "POST", headers: { "Content-Type": "application/json", ...authHeaders() }, body: JSON.stringify({ manifest }) });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? res.statusText);
    return res.blob();
  },
  previewPlugin: (src: PluginSource) => request<PluginPreview>("/api/plugins/preview", json("POST", src)),
  installPlugin: (src: PluginSource, replace = false) => request<Plugin>("/api/plugins/install", json("POST", { ...src, replace })),
  setPluginEnabled: (id: string, enabled: boolean) => request<Plugin>(`/api/plugins/${id}`, json("PATCH", { enabled })),
  uninstallPlugin: (id: string) => request(`/api/plugins/${id}`, json("DELETE")),
  exportPlugin: (b: PluginExportInput) =>
    request<{ manifest: Record<string, unknown>; warnings: string[]; filename: string }>("/api/plugins/export", json("POST", b)),

  // runs (traces)
  listRuns: (params: { agent_id?: string; kind?: string; limit?: number } = {}) =>
    request<Run[]>(`/api/runs?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== "").map(([k, v]) => [k, String(v)]))}`),
  getRun: (id: string) => request<Run>(`/api/runs/${id}`),
  runStats: (agentId?: string) =>
    request<{ runs: number; input_tokens: number; output_tokens: number; cost_usd: number; avg_duration_ms: number; errors: number }>(
      `/api/runs/stats${agentId ? `?agent_id=${agentId}` : ""}`,
    ),

  // versions
  listVersions: (agentId: string) => request<AgentVersion[]>(`/api/agents/${agentId}/versions`),
  restoreVersion: (agentId: string, version: number) => request<Agent>(`/api/agents/${agentId}/versions/${version}/restore`, json("POST")),

  // evals
  listEvalCases: (agentId: string) => request<EvalCase[]>(`/api/agents/${agentId}/evals/cases`),
  addEvalCases: (agentId: string, cases: Omit<EvalCase, "id" | "agent_id">[]) => request<EvalCase[]>(`/api/agents/${agentId}/evals/cases`, json("POST", cases)),
  updateEvalCase: (id: string, c: Omit<EvalCase, "id" | "agent_id">) => request<EvalCase>(`/api/evals/cases/${id}`, json("PUT", c)),
  deleteEvalCase: (id: string) => request(`/api/evals/cases/${id}`, json("DELETE")),
  runEvals: (agentId: string) => request<EvalRun>(`/api/agents/${agentId}/evals/run`, json("POST")),
  listEvalRuns: (agentId: string) => request<EvalRun[]>(`/api/agents/${agentId}/evals/runs`),
  getEvalRun: (id: string) => request<EvalRun>(`/api/evals/runs/${id}`),

  // auth & admin
  authStatus: () => request<{ auth_enabled: boolean; user: User | null }>("/api/auth/status"),
  login: (email: string, password: string) => request<{ token: string; user: User }>("/api/auth/login", json("POST", { email, password })),
  logout: () => request("/api/auth/logout", json("POST")),
  listUsers: () => request<User[]>("/api/users"),
  createUser: (b: { email: string; name: string; role: Role; password: string }) => request<User>("/api/users", json("POST", b)),
  updateUser: (id: string, b: { name?: string; role?: Role; password?: string }) => request<User>(`/api/users/${id}`, json("PATCH", b)),
  deleteUser: (id: string) => request(`/api/users/${id}`, json("DELETE")),
  listSecrets: () => request<SecretInfo[]>("/api/secrets"),
  putSecret: (name: string, value: string) => request("/api/secrets", json("PUT", { name, value })),
  deleteSecret: (name: string) => request(`/api/secrets/${name}`, json("DELETE")),
  getSlack: () =>
    request<{ default_agent_id: string; channel_agents: Record<string, string>; configured: { bot_token: boolean; signing_secret: boolean } }>("/api/settings/slack"),
  putSlack: (b: { default_agent_id: string; channel_agents: Record<string, string> }) => request("/api/settings/slack", json("PUT", b)),
  getNetwork: () => request<{ allowlist: string[]; block_private: boolean; always_allowed: string[] }>("/api/settings/network"),
  putNetwork: (b: { allowlist: string[]; block_private: boolean }) => request("/api/settings/network", json("PUT", b)),

  // workflows
  listWorkflows: () => request<Workflow[]>("/api/workflows"),
  getWorkflow: (id: string) => request<Workflow>(`/api/workflows/${id}`),
  createWorkflow: (b: { name: string; description?: string }) => request<Workflow>("/api/workflows", json("POST", b)),
  saveWorkflow: (id: string, b: Pick<Workflow, "name" | "description" | "nodes" | "edges">) => request<Workflow>(`/api/workflows/${id}`, json("PUT", b)),
  deleteWorkflow: (id: string) => request(`/api/workflows/${id}`, json("DELETE")),
  runWorkflow: (id: string, input: string, signal?: AbortSignal) =>
    streamSSE(`/api/workflows/${id}/run`, { input }, signal) as unknown as AsyncGenerator<WorkflowEvent>,

  // memory
  listMemories: (agentId: string) => request<{ id: string; content: string; created_at: string }[]>(`/api/agents/${agentId}/memories`),
  deleteMemory: (id: string) => request(`/api/memories/${id}`, json("DELETE")),

  // publishing
  listKeys: (agentId?: string) => request<ApiKey[]>(`/api/keys${agentId ? `?agent_id=${agentId}` : ""}`),
  createKey: (b: { name: string; agent_id: string; allowed_origins: string[]; rate_limit_per_min: number }) => request<ApiKey>("/api/keys", json("POST", b)),
  revokeKey: (id: string) => request(`/api/keys/${id}`, json("DELETE")),
  listTriggers: (agentId: string) => request<Trigger[]>(`/api/agents/${agentId}/triggers`),
  createTrigger: (agentId: string, b: TriggerInput) => request<Trigger>(`/api/agents/${agentId}/triggers`, json("POST", b)),
  updateTrigger: (id: string, b: TriggerInput) => request<Trigger>(`/api/triggers/${id}`, json("PUT", b)),
  deleteTrigger: (id: string) => request(`/api/triggers/${id}`, json("DELETE")),
  runTrigger: (id: string) => request<{ answer: string; status: string; error: string; run_id: string; delivery: string }>(`/api/triggers/${id}/run`, json("POST")),

  // agents
  listAgents: () => request<Agent[]>("/api/agents"),
  getAgent: (id: string) => request<Agent>(`/api/agents/${id}`),
  createAgent: (b: AgentInput) => request<Agent>("/api/agents", json("POST", b)),
  updateAgent: (id: string, b: AgentInput) => request<Agent>(`/api/agents/${id}`, json("PUT", b)),
  deleteAgent: (id: string) => request(`/api/agents/${id}`, json("DELETE")),
  listConversations: (agentId: string) => request<Conversation[]>(`/api/agents/${agentId}/conversations`),
  getMessages: (convId: string) => request<TranscriptMessage[]>(`/api/conversations/${convId}/messages`),
  getPending: (convId: string) => request<Approval | null>(`/api/conversations/${convId}/pending`),
  resumeAgent: (agentId: string, conversationId: string, decisions: Decision[], signal?: AbortSignal) =>
    streamSSE(`/api/agents/${agentId}/resume`, { conversation_id: conversationId, decisions }, signal),
  deleteConversation: (convId: string) => request(`/api/conversations/${convId}`, json("DELETE")),
};

export type AgentInput = Pick<Agent, "name" | "description" | "system_prompt" | "provider" | "model" | "kb_ids" | "skill_ids" | "tool_ids"> &
  Partial<Pick<Agent, "guardrails" | "memory" | "response_schema">>;

export type ChatEvent =
  | { event: "conversation"; data: { id: string } }
  | { event: "token"; data: { text: string } }
  | { event: "tool_call"; data: { id: string; name: string; args: Record<string, unknown> } }
  | { event: "tool_result"; data: { tool_call_id: string; name: string; content: string } }
  | { event: "error"; data: { message: string } }
  | { event: "warning"; data: { message: string } }
  | { event: "approval"; data: Approval }
  | { event: "run"; data: RunSummary }
  | { event: "structured"; data: Record<string, unknown> }
  | { event: "done"; data: Record<string, never> };

/** A LangGraph human-in-the-loop interrupt: tool calls waiting for the user's decision. */
export interface Approval {
  interrupt_id: string | null;
  action_requests: { name: string; args: Record<string, unknown>; description?: string }[];
  review_configs: { action_name: string; allowed_decisions: ("approve" | "edit" | "reject")[] }[];
}

export type Decision =
  | { type: "approve" }
  | { type: "reject"; message?: string }
  | { type: "edit"; edited_action: { name: string; args: Record<string, unknown> } };

/** POST a chat message and yield server-sent events as they arrive. */
export function streamChat(agentId: string, message: string, conversationId: string | null, signal?: AbortSignal): AsyncGenerator<ChatEvent> {
  return streamSSE(`/api/agents/${agentId}/chat`, { message, conversation_id: conversationId }, signal);
}

export const builderApi = {
  status: () => request<{ available: boolean; provider: string; model: string; error: string }>("/api/builder/status"),
  listConversations: () => request<Conversation[]>("/api/builder/conversations"),
  getConversation: (id: string) => request<{ messages: TranscriptMessage[]; pending: Approval | null }>(`/api/builder/conversations/${id}/messages`),
  deleteConversation: (id: string) => request(`/api/builder/conversations/${id}`, json("DELETE")),
  send: (message: string, conversationId: string | null, signal?: AbortSignal, context?: string) =>
    streamSSE("/api/builder/chat", { message, conversation_id: conversationId, context }, signal),
  resume: (conversationId: string, decisions: Decision[], signal?: AbortSignal) =>
    streamSSE("/api/builder/resume", { conversation_id: conversationId, decisions }, signal),
};

/** POST JSON and yield the server-sent events of the response as they arrive. */
export async function* streamSSE(path: string, body: unknown, signal?: AbortSignal): AsyncGenerator<ChatEvent> {
  const res = await fetch(`${API_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify(body),
    signal,
  });
  onUnauthorized(res);
  if (!res.ok || !res.body) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {}
    throw new Error(detail);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buffer.indexOf("\n\n")) !== -1) {
      const raw = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      let event = "message";
      let data = "";
      for (const line of raw.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (data) yield { event, data: JSON.parse(data) } as ChatEvent;
    }
  }
}
