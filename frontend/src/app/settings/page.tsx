"use client";

import { Globe, KeyRound, Lock, MessageCircle, Plus, ShieldCheck, Trash2, Users } from "lucide-react";
import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { useAuth } from "@/components/AuthGate";
import { Badge, Button, Card, ErrorText, Input, Label, PageHeader, Select, Textarea } from "@/components/ui";
import { Agent, api, API_URL, Role, SecretInfo, setToken, User } from "@/lib/api";
import { fmtTime } from "@/lib/format";

function Section({ icon, title, subtitle, children }: { icon: ReactNode; title: string; subtitle: string; children: ReactNode }) {
  return (
    <Card className="space-y-4">
      <div>
        <h2 className="flex items-center gap-2 font-semibold">
          {icon} {title}
        </h2>
        <p className="mt-0.5 text-sm text-zinc-500">{subtitle}</p>
      </div>
      {children}
    </Card>
  );
}

function SecretsSection() {
  const [items, setItems] = useState<SecretInfo[]>([]);
  const [name, setName] = useState("");
  const [value, setValue] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => api.listSecrets().then(setItems).catch((e) => setError(e.message)), []);
  useEffect(() => {
    load();
  }, [load]);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.putSecret(editing ?? name, value);
      setName("");
      setValue("");
      setEditing(null);
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <Section icon={<KeyRound size={17} className="text-indigo-600" />} title="Secrets" subtitle="API keys and tokens, encrypted on this server. Use them in tools as ${NAME}. Model provider keys set here work immediately.">
      <div className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-800 dark:border-zinc-800">
        {items.map((s) => (
          <div key={s.name} className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
            <code className="font-medium">{s.name}</code>
            {s.stored ? <Badge color="green">set</Badge> : s.from_env_file ? <Badge>from .env</Badge> : <Badge color="amber">not set</Badge>}
            {s.updated_at && <span className="text-xs text-zinc-500">updated {fmtTime(s.updated_at)}</span>}
            <div className="ml-auto flex gap-1">
              <Button variant="ghost" className="px-2 py-1 text-xs" onClick={() => (setEditing(s.name), setValue(""))}>
                {s.stored ? "Replace" : "Set"}
              </Button>
              {s.stored && (
                <Button variant="danger" className="px-2" aria-label={`Delete ${s.name}`} onClick={() => confirm(`Delete ${s.name}?`) && api.deleteSecret(s.name).then(load)}>
                  <Trash2 size={13} />
                </Button>
              )}
            </div>
          </div>
        ))}
      </div>
      <form onSubmit={save} className="flex flex-wrap gap-2">
        {editing ? (
          <code className="flex items-center rounded-lg bg-zinc-100 px-3 text-sm dark:bg-zinc-800">{editing}</code>
        ) : (
          <Input className="w-56 font-mono" value={name} onChange={(e) => setName(e.target.value.toUpperCase())} placeholder="TAVILY_API_KEY" />
        )}
        <Input className="min-w-60 flex-1" type="password" autoComplete="off" value={value} onChange={(e) => setValue(e.target.value)} placeholder="Value (never shown again)" />
        <Button type="submit" disabled={!value || (!editing && !name)}>
          <Plus size={14} /> Save
        </Button>
        {editing && (
          <Button type="button" variant="ghost" onClick={() => setEditing(null)}>
            Cancel
          </Button>
        )}
      </form>
      <ErrorText error={error} />
      <p className="text-xs text-zinc-500">The encryption key is stored in backend/data/secrets.key (or set SECRETS_KEY). Back it up with your data.</p>
    </Section>
  );
}

function SlackSection() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [cfg, setCfg] = useState<{ default_agent_id: string; rows: { channel: string; agent: string }[]; configured: { bot_token: boolean; signing_secret: boolean } } | null>(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.listAgents().then(setAgents).catch(() => {});
    api
      .getSlack()
      .then((s) => setCfg({ default_agent_id: s.default_agent_id, rows: Object.entries(s.channel_agents).map(([channel, agent]) => ({ channel, agent })), configured: s.configured }))
      .catch((e) => setError(e.message));
  }, []);
  if (!cfg) return null;
  const save = async () => {
    try {
      await api.putSlack({ default_agent_id: cfg.default_agent_id, channel_agents: Object.fromEntries(cfg.rows.filter((r) => r.channel && r.agent).map((r) => [r.channel, r.agent])) });
      setSaved(true);
      setTimeout(() => setSaved(false), 1500);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const ready = cfg.configured.bot_token && cfg.configured.signing_secret;
  return (
    <Section icon={<MessageCircle size={17} className="text-emerald-600" />} title="Slack" subtitle="Answer @mentions and direct messages in Slack with an agent. Replies go in the thread, and each thread keeps its own conversation.">
      <div className="flex flex-wrap gap-2 text-xs">
        <Badge color={cfg.configured.bot_token ? "green" : "amber"}>SLACK_BOT_TOKEN {cfg.configured.bot_token ? "set" : "missing"}</Badge>
        <Badge color={cfg.configured.signing_secret ? "green" : "amber"}>SLACK_SIGNING_SECRET {cfg.configured.signing_secret ? "set" : "missing"}</Badge>
      </div>
      {!ready && (
        <ol className="list-decimal space-y-1 pl-5 text-sm text-zinc-600 dark:text-zinc-400">
          <li>Create a Slack app (api.slack.com/apps) with bot scopes <code>app_mentions:read</code>, <code>chat:write</code>, <code>im:history</code>.</li>
          <li>Install it to your workspace; add its Bot token and Signing secret above under Secrets as SLACK_BOT_TOKEN and SLACK_SIGNING_SECRET.</li>
          <li>
            Event Subscriptions → Request URL: <code>{API_URL}/v1/slack/events</code> (must be reachable from Slack), bot events <code>app_mention</code> and <code>message.im</code>.
          </li>
        </ol>
      )}
      <div>
        <Label>Default agent</Label>
        <Select value={cfg.default_agent_id} onChange={(e) => setCfg({ ...cfg, default_agent_id: e.target.value })}>
          <option value="">— none —</option>
          {agents.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </Select>
      </div>
      <div className="space-y-2">
        <Label hint="Slack channel id (e.g. C0123ABC) → agent">Per-channel agents</Label>
        {cfg.rows.map((r, i) => (
          <div key={i} className="flex gap-2">
            <Input className="w-44 font-mono" value={r.channel} onChange={(e) => setCfg({ ...cfg, rows: cfg.rows.map((x, j) => (j === i ? { ...x, channel: e.target.value } : x)) })} placeholder="C0123ABC" />
            <Select value={r.agent} onChange={(e) => setCfg({ ...cfg, rows: cfg.rows.map((x, j) => (j === i ? { ...x, agent: e.target.value } : x)) })}>
              <option value="">Choose agent…</option>
              {agents.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </Select>
            <Button variant="danger" className="px-2" aria-label="Remove" onClick={() => setCfg({ ...cfg, rows: cfg.rows.filter((_, j) => j !== i) })}>
              <Trash2 size={13} />
            </Button>
          </div>
        ))}
        <Button variant="ghost" className="px-2 py-1 text-xs" onClick={() => setCfg({ ...cfg, rows: [...cfg.rows, { channel: "", agent: "" }] })}>
          <Plus size={12} /> Add channel
        </Button>
      </div>
      <ErrorText error={error} />
      <div className="flex items-center justify-end gap-2">
        {saved && <span className="text-xs text-emerald-600">Saved</span>}
        <Button onClick={save}>Save Slack settings</Button>
      </div>
    </Section>
  );
}

function NetworkSection() {
  const [allow, setAllow] = useState("");
  const [blockPrivate, setBlockPrivate] = useState(false);
  const [always, setAlways] = useState<string[]>([]);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api
      .getNetwork()
      .then((n) => (setAllow(n.allowlist.join("\n")), setBlockPrivate(n.block_private), setAlways(n.always_allowed)))
      .catch((e) => setError(e.message));
  }, []);
  const save = async () => {
    try {
      await api.putNetwork({ allowlist: allow.split(/[\n,]/).map((x) => x.trim()).filter(Boolean), block_private: blockPrivate });
      setSaved(true);
      setTimeout(() => setSaved(false), 1500);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <Section icon={<Globe size={17} className="text-sky-600" />} title="Network" subtitle="Control which hosts tools, URL knowledge sources, crawls, MCP servers, plugin downloads and trigger deliveries may reach.">
      <div>
        <Label hint="one per line; * wildcards allowed; empty = any host">Allowed hosts</Label>
        <Textarea rows={4} className="font-mono text-xs" value={allow} onChange={(e) => setAllow(e.target.value)} placeholder={"api.tavily.com\n*.example.com"} />
        <p className="mt-1 text-xs text-zinc-500">Always allowed: {always.join(", ")}</p>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={blockPrivate} onChange={(e) => setBlockPrivate(e.target.checked)} className="h-4 w-4 accent-indigo-600" />
        Block private network addresses (localhost, 10.x, 192.168.x …) unless listed above
      </label>
      <ErrorText error={error} />
      <div className="flex items-center justify-end gap-2">
        {saved && <span className="text-xs text-emerald-600">Saved</span>}
        <Button onClick={save}>Save network policy</Button>
      </div>
    </Section>
  );
}

function UsersSection() {
  const { user: me, authEnabled, refresh } = useAuth();
  const [users, setUsers] = useState<User[]>([]);
  const [form, setForm] = useState({ email: "", name: "", role: "editor" as Role, password: "" });
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    if (authEnabled) api.listUsers().then(setUsers).catch((e) => setError(e.message));
  }, [authEnabled]);
  useEffect(() => {
    load();
  }, [load]);

  const add = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const u = await api.createUser(form);
      if (u.token) {
        setToken(u.token); // first admin: signed in right away
        refresh();
      }
      setForm({ email: "", name: "", role: "editor", password: "" });
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <Section
      icon={<Users size={17} className="text-violet-600" />}
      title="Users & sign-in"
      subtitle={authEnabled ? "Viewers can chat; editors build agents and the library; admins also manage users, secrets and settings." : "Sign-in is off — anyone who can open this app has full access. Create the first admin to turn it on."}
    >
      {authEnabled && (
        <div className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-800 dark:border-zinc-800">
          {users.map((u) => (
            <div key={u.id} className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
              <span className="font-medium">{u.name || u.email}</span>
              <span className="text-xs text-zinc-500">{u.email}</span>
              {u.id === me?.id && <Badge color="indigo">you</Badge>}
              <div className="ml-auto flex items-center gap-1">
                <Select className="w-auto py-1 text-xs" value={u.role} onChange={(e) => api.updateUser(u.id, { role: e.target.value as Role }).then(load).catch((err) => setError(err.message))}>
                  <option value="admin">admin</option>
                  <option value="editor">editor</option>
                  <option value="viewer">viewer</option>
                </Select>
                {u.id !== me?.id && (
                  <Button variant="danger" className="px-2" aria-label={`Delete ${u.email}`} onClick={() => confirm(`Delete ${u.email}?`) && api.deleteUser(u.id).then(load).catch((err) => setError(err.message))}>
                    <Trash2 size={13} />
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
      <form onSubmit={add} className="grid gap-3 sm:grid-cols-2">
        <div>
          <Label>Email</Label>
          <Input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </div>
        <div>
          <Label>Name</Label>
          <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </div>
        <div>
          <Label hint="at least 8 characters">Password</Label>
          <Input type="password" required minLength={8} autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </div>
        <div>
          <Label>Role</Label>
          <Select value={authEnabled ? form.role : "admin"} disabled={!authEnabled} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
            <option value="admin">admin</option>
            <option value="editor">editor</option>
            <option value="viewer">viewer</option>
          </Select>
        </div>
        <div className="flex items-end justify-end sm:col-span-2">
          <Button type="submit">
            {authEnabled ? (
              <>
                <Plus size={14} /> Add user
              </>
            ) : (
              <>
                <Lock size={14} /> Create admin & turn on sign-in
              </>
            )}
          </Button>
        </div>
      </form>
      <ErrorText error={error} />
    </Section>
  );
}

export default function SettingsPage() {
  const { user, authEnabled } = useAuth();
  const isAdmin = !authEnabled || user?.role === "admin";
  return (
    <div className="mx-auto max-w-4xl p-6 md:p-10">
      <PageHeader title="Settings" subtitle="Secrets, network access and who can use this Agent Builder." />
      {!isAdmin ? (
        <Card className="flex items-center gap-2 text-sm text-zinc-600">
          <ShieldCheck size={16} /> Only admins can change settings.
        </Card>
      ) : (
        <div className="space-y-6">
          <UsersSection />
          <SecretsSection />
          <SlackSection />
          <NetworkSection />
        </div>
      )}
    </div>
  );
}
