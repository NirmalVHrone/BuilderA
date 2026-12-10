"use client";

import {
  addEdge,
  Background,
  Controls,
  MarkerType,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Connection,
  type Edge,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { AlertTriangle, ArrowLeft, Play, Save, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Badge, Button, cn, Input, Label, Select, Spinner, Textarea } from "@/components/ui";
import { FlowNode, NODE_META, WFNode, WFNodeData, WFNodeType } from "@/components/workflow/FlowNode";
import { Agent, api, Workflow, WorkflowEdge, WorkflowNode } from "@/lib/api";

const nodeTypes = { wf: FlowNode };
const PALETTE: WFNodeType[] = ["agent", "llm", "router", "condition", "output"];

function summary(type: WFNodeType, config: Record<string, unknown>, agents: Agent[]): string {
  if (type === "agent") return agents.find((a) => a.id === config.agent_id)?.name ?? "Choose an agent";
  if (type === "router") return ((config.routes as string[]) ?? []).filter(Boolean).join(" · ") || "Add routes";
  if (type === "condition") return `${String(config.op ?? "contains")} “${String(config.compare ?? "")}”`;
  if (type === "llm") return String(config.prompt ?? "").slice(0, 80) || "Write a prompt";
  if (type === "output") return String(config.template ?? "") || "Last step's result";
  return "";
}

const toFlowNode = (n: WorkflowNode, agents: Agent[]): WFNode => ({
  id: n.id,
  type: "wf",
  position: n.position,
  data: { type: n.type, label: n.label, config: n.config ?? {}, summary: summary(n.type, n.config ?? {}, agents) },
});

const edgeStyle = (label?: string): Partial<Edge> => ({
  markerEnd: { type: MarkerType.ArrowClosed },
  label: label || undefined,
  labelBgPadding: [6, 3],
  labelBgBorderRadius: 6,
  labelStyle: { fontSize: 11, fontWeight: 600 },
  style: { strokeWidth: 1.5 },
});

function Editor() {
  const { id } = useParams<{ id: string }>();
  const flow = useReactFlow();
  const [wf, setWf] = useState<Workflow | null>(null);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [nodes, setNodes, onNodesChange] = useNodesState<WFNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selected, setSelected] = useState<{ kind: "node" | "edge"; id: string } | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [runInput, setRunInput] = useState("");
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<{ output: string; run_id: string; error?: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.getWorkflow(id), api.listAgents()])
      .then(([w, a]) => {
        setWf(w);
        setAgents(a);
        setNodes(w.nodes.map((n) => toFlowNode(n, a)));
        setEdges(w.edges.map((e) => ({ id: e.id, source: e.source, target: e.target, ...edgeStyle(e.label) })));
        setProblems(w.problems ?? []);
      })
      .catch((e) => setError(e.message));
  }, [id, setNodes, setEdges]);

  const markDirty = () => setDirty(true);

  const onConnect = useCallback(
    (c: Connection) => {
      const src = nodes.find((n) => n.id === c.source);
      let label = "";
      const used = edges.filter((e) => e.source === c.source).map((e) => String(e.label ?? ""));
      if (src?.data.type === "router") label = ((src.data.config.routes as string[]) ?? []).find((r) => r && !used.includes(r)) ?? "";
      if (src?.data.type === "condition") label = used.includes("true") ? "false" : "true";
      setEdges((eds) => addEdge({ ...c, id: `e-${c.source}-${c.target}-${eds.length + 1}`, ...edgeStyle(label) }, eds));
      markDirty();
    },
    [nodes, edges, setEdges],
  );

  const addNode = (type: WFNodeType) => {
    let n = nodes.filter((x) => x.data.type === type).length + 1;
    while (nodes.some((x) => x.id === `${type}_${n}`)) n++;
    const nid = `${type}_${n}`;
    const defaults: Record<WFNodeType, Record<string, unknown>> = {
      input: {},
      agent: { agent_id: "", prompt: "{{input}}" },
      llm: { prompt: "" },
      router: { instructions: "", routes: ["", ""], value: "{{input}}" },
      condition: { value: "{{input}}", op: "contains", compare: "" },
      output: { template: "" },
    };
    const center = flow.screenToFlowPosition({ x: window.innerWidth / 2 - 100, y: window.innerHeight / 2 - 60 });
    const node: WFNode = toFlowNode({ id: nid, type, label: NODE_META[type].label, position: center, config: defaults[type] }, agents);
    setNodes((ns) => [...ns, node]);
    setSelected({ kind: "node", id: nid });
    markDirty();
  };

  const updateNode = (nid: string, patch: Partial<WFNodeData>) => {
    setNodes((ns) =>
      ns.map((n) => {
        if (n.id !== nid) return n;
        const data = { ...n.data, ...patch, status: undefined, output: undefined };
        return { ...n, data: { ...data, summary: summary(data.type, data.config, agents) } };
      }),
    );
    markDirty();
  };

  const removeSelected = () => {
    if (!selected) return;
    if (selected.kind === "node") {
      if (nodes.find((n) => n.id === selected.id)?.data.type === "input") return;
      setNodes((ns) => ns.filter((n) => n.id !== selected.id));
      setEdges((es) => es.filter((e) => e.source !== selected.id && e.target !== selected.id));
    } else setEdges((es) => es.filter((e) => e.id !== selected.id));
    setSelected(null);
    markDirty();
  };

  const serialize = () => ({
    name: wf?.name ?? "Workflow",
    description: wf?.description ?? "",
    nodes: nodes.map((n) => ({ id: n.id, type: n.data.type, label: n.data.label, position: n.position, config: n.data.config })) as WorkflowNode[],
    edges: edges.map((e) => ({ id: e.id, source: e.source, target: e.target, label: String(e.label ?? "") })) as WorkflowEdge[],
  });

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const w = await api.saveWorkflow(id, serialize());
      setWf(w);
      setProblems(w.problems ?? []);
      setDirty(false);
      return w.problems ?? [];
    } catch (e) {
      setError((e as Error).message);
      return ["save failed"];
    } finally {
      setSaving(false);
    }
  };

  const run = async () => {
    if (!runInput.trim()) return;
    const probs = await save();
    if (probs.length) return;
    setRunning(true);
    setResult(null);
    setNodes((ns) => ns.map((n) => ({ ...n, data: { ...n.data, status: undefined, output: undefined } })));
    const reached = new Set<string>();
    try {
      for await (const ev of api.runWorkflow(id, runInput)) {
        if (ev.event === "node") {
          reached.add(ev.data.node_id);
          setNodes((ns) =>
            ns.map((n) => (n.id === ev.data.node_id ? { ...n, data: { ...n.data, status: ev.data.error ? "error" : "done", output: ev.data.error || ev.data.output_preview } } : n)),
          );
        } else if (ev.event === "result") setResult((r) => ({ ...r, output: ev.data.output, run_id: ev.data.run_id }));
        else if (ev.event === "error") setResult((r) => ({ output: r?.output ?? "", run_id: r?.run_id ?? "", error: ev.data.message }));
      }
      setNodes((ns) => ns.map((n) => (reached.has(n.id) ? n : { ...n, data: { ...n.data, status: "skipped" } })));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRunning(false);
    }
  };

  const sel = selected?.kind === "node" ? nodes.find((n) => n.id === selected.id) : undefined;
  const selEdge = selected?.kind === "edge" ? edges.find((e) => e.id === selected.id) : undefined;
  const edgeSource = selEdge ? nodes.find((n) => n.id === selEdge.source) : undefined;
  const upstream = useMemo(() => {
    if (!sel) return [];
    const seen = new Set<string>();
    const walk = (nid: string) => edges.filter((e) => e.target === nid).forEach((e) => !seen.has(e.source) && (seen.add(e.source), walk(e.source)));
    walk(sel.id);
    return nodes.filter((n) => seen.has(n.id) && n.data.type !== "input");
  }, [sel, edges, nodes]);

  const cfg = (sel?.data.config ?? {}) as Record<string, string | string[]>;
  const setCfg = (patch: Record<string, unknown>) => sel && updateNode(sel.id, { config: { ...sel.data.config, ...patch } });
  const varHint = (
    <div className="mt-1 flex flex-wrap gap-1">
      {["input", ...upstream.map((n) => n.id)].map((v) => (
        <code key={v} className="rounded bg-zinc-100 px-1 text-[10px] dark:bg-zinc-800">{`{{${v}}}`}</code>
      ))}
    </div>
  );

  return (
    <div className="flex h-[calc(100vh-7rem)] flex-col md:h-screen">
      <header className="flex flex-wrap items-center gap-3 border-b border-zinc-200 px-4 py-2.5 dark:border-zinc-800">
        <Link href="/workflows" className="text-zinc-500 hover:text-zinc-800" aria-label="Back to workflows">
          <ArrowLeft size={16} />
        </Link>
        <Input
          className="w-64 py-1.5 font-semibold"
          value={wf?.name ?? ""}
          onChange={(e) => wf && (setWf({ ...wf, name: e.target.value }), markDirty())}
          aria-label="Workflow name"
        />
        {dirty && <Badge color="amber">unsaved</Badge>}
        <div className="ml-auto flex gap-2">
          <Button variant="secondary" onClick={save} disabled={saving}>
            {saving ? <Spinner size={14} /> : <Save size={14} />} Save
          </Button>
        </div>
      </header>
      {(problems.length > 0 || error) && (
        <div className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
          {error && <p className="text-red-700">{error}</p>}
          {problems.map((p) => (
            <p key={p} className="flex items-center gap-1.5">
              <AlertTriangle size={12} /> {p}
            </p>
          ))}
        </div>
      )}
      <div className="flex min-h-0 flex-1">
        <aside className="w-40 shrink-0 space-y-1.5 border-r border-zinc-200 p-3 dark:border-zinc-800">
          <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-zinc-500">Add step</div>
          {PALETTE.map((t) => {
            const M = NODE_META[t];
            return (
              <button key={t} onClick={() => addNode(t)} className="flex w-full items-center gap-2 rounded-lg border border-zinc-200 px-2 py-1.5 text-left text-sm hover:border-indigo-300 hover:bg-indigo-50/50 dark:border-zinc-800 dark:hover:bg-indigo-950/30">
                <span className={cn("flex h-5 w-5 items-center justify-center rounded", M.color)}>
                  <M.icon size={12} />
                </span>
                {M.label}
              </button>
            );
          })}
          <p className="pt-2 text-[11px] leading-snug text-zinc-500">Drag from a node&apos;s right dot to another node to connect them.</p>
        </aside>

        <div className="relative min-w-0 flex-1">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={(ch) => (onNodesChange(ch), Array.from(ch).some((c) => c.type === "position" && c.dragging === false) && markDirty())}
            onEdgesChange={(ch) => (onEdgesChange(ch), Array.from(ch).some((c) => c.type === "remove") && markDirty())}
            onConnect={onConnect}
            onNodeClick={(_, n) => setSelected({ kind: "node", id: n.id })}
            onEdgeClick={(_, e) => setSelected({ kind: "edge", id: e.id })}
            onPaneClick={() => setSelected(null)}
            fitView
            fitViewOptions={{ padding: 0.3 }}
            deleteKeyCode={null}
          >
            <Background gap={18} size={1} />
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>

        <aside className="w-80 shrink-0 overflow-y-auto border-l border-zinc-200 p-4 dark:border-zinc-800">
          {!selected && (
            <div className="text-sm text-zinc-500">
              <p className="font-medium text-zinc-700 dark:text-zinc-300">Select a step or connection to configure it.</p>
              <p className="mt-2">Use <code className="text-xs">{"{{input}}"}</code> for the workflow input and <code className="text-xs">{"{{step_id}}"}</code> (or <code className="text-xs">{"{{step_id.field}}"}</code> for JSON) for another step&apos;s result.</p>
            </div>
          )}
          {sel && (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <Badge>{NODE_META[sel.data.type].label}</Badge>
                {sel.data.type !== "input" && (
                  <Button variant="danger" className="px-2 py-1 text-xs" onClick={removeSelected}>
                    <Trash2 size={12} /> Delete
                  </Button>
                )}
              </div>
              <div>
                <Label>Name</Label>
                <Input value={sel.data.label} onChange={(e) => updateNode(sel.id, { label: e.target.value })} />
                <p className="mt-1 font-mono text-[11px] text-zinc-400">{`{{${sel.id}}}`}</p>
              </div>
              {sel.data.type === "agent" && (
                <>
                  <div>
                    <Label>Agent</Label>
                    <Select value={String(cfg.agent_id ?? "")} onChange={(e) => setCfg({ agent_id: e.target.value })}>
                      <option value="">Choose…</option>
                      {agents.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.name}
                        </option>
                      ))}
                    </Select>
                  </div>
                  <div>
                    <Label>Message to the agent</Label>
                    <Textarea rows={4} className="font-mono text-xs" value={String(cfg.prompt ?? "")} onChange={(e) => setCfg({ prompt: e.target.value })} />
                    {varHint}
                  </div>
                </>
              )}
              {sel.data.type === "llm" && (
                <>
                  <div>
                    <Label>Prompt</Label>
                    <Textarea rows={6} className="font-mono text-xs" value={String(cfg.prompt ?? "")} onChange={(e) => setCfg({ prompt: e.target.value })} placeholder="Rewrite this politely: {{input}}" />
                    {varHint}
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <Label>Provider</Label>
                      <Select value={String(cfg.provider ?? "")} onChange={(e) => setCfg({ provider: e.target.value })}>
                        <option value="">Default</option>
                        <option value="anthropic">Anthropic</option>
                        <option value="openai">OpenAI</option>
                      </Select>
                    </div>
                    <div>
                      <Label>Model</Label>
                      <Input value={String(cfg.model ?? "")} onChange={(e) => setCfg({ model: e.target.value })} placeholder="default" />
                    </div>
                  </div>
                </>
              )}
              {sel.data.type === "router" && (
                <>
                  <div>
                    <Label>How to decide</Label>
                    <Textarea rows={3} value={String(cfg.instructions ?? "")} onChange={(e) => setCfg({ instructions: e.target.value })} placeholder="Classify the customer's request by which team should handle it." />
                  </div>
                  <div>
                    <Label hint="one per line">Routes</Label>
                    <Textarea rows={3} value={((cfg.routes as string[]) ?? []).join("\n")} onChange={(e) => setCfg({ routes: e.target.value.split("\n") })} placeholder={"billing\ntechnical\nother"} />
                    <p className="mt-1 text-[11px] text-zinc-500">Connect one outgoing line per route, then click each line to set its route.</p>
                  </div>
                  <div>
                    <Label>Text to classify</Label>
                    <Input className="font-mono text-xs" value={String(cfg.value ?? "{{input}}")} onChange={(e) => setCfg({ value: e.target.value })} />
                  </div>
                </>
              )}
              {sel.data.type === "condition" && (
                <>
                  <div>
                    <Label>Check this text</Label>
                    <Input className="font-mono text-xs" value={String(cfg.value ?? "")} onChange={(e) => setCfg({ value: e.target.value })} />
                    {varHint}
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <Select value={String(cfg.op ?? "contains")} onChange={(e) => setCfg({ op: e.target.value })}>
                      <option value="contains">contains</option>
                      <option value="not_contains">doesn&apos;t contain</option>
                      <option value="equals">equals</option>
                      <option value="regex">matches regex</option>
                      <option value="not_empty">is not empty</option>
                    </Select>
                    {cfg.op !== "not_empty" && <Input value={String(cfg.compare ?? "")} onChange={(e) => setCfg({ compare: e.target.value })} placeholder="refund" />}
                  </div>
                  <p className="text-[11px] text-zinc-500">Connect a “true” and a “false” line.</p>
                </>
              )}
              {sel.data.type === "output" && (
                <div>
                  <Label hint="blank = the previous step's result">Result</Label>
                  <Textarea rows={4} className="font-mono text-xs" value={String(cfg.template ?? "")} onChange={(e) => setCfg({ template: e.target.value })} />
                  {varHint}
                </div>
              )}
              {sel.data.output && (
                <div>
                  <Label>Last run</Label>
                  <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-zinc-50 p-2 text-xs dark:bg-zinc-900">{sel.data.output}</pre>
                </div>
              )}
            </div>
          )}
          {selEdge && (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <Badge>Connection</Badge>
                <Button variant="danger" className="px-2 py-1 text-xs" onClick={removeSelected}>
                  <Trash2 size={12} /> Delete
                </Button>
              </div>
              {edgeSource?.data.type === "router" || edgeSource?.data.type === "condition" ? (
                <div>
                  <Label>Take this path when</Label>
                  <Select
                    value={String(selEdge.label ?? "")}
                    onChange={(e) => (setEdges((es) => es.map((x) => (x.id === selEdge.id ? { ...x, ...edgeStyle(e.target.value) } : x))), markDirty())}
                  >
                    <option value="">Choose…</option>
                    {(edgeSource.data.type === "router" ? ((edgeSource.data.config.routes as string[]) ?? []).filter(Boolean) : ["true", "false"]).map((r) => (
                      <option key={r} value={r}>
                        {r}
                      </option>
                    ))}
                  </Select>
                </div>
              ) : (
                <p className="text-sm text-zinc-500">Runs the next step after the previous one finishes.</p>
              )}
            </div>
          )}
        </aside>
      </div>

      <div className="border-t border-zinc-200 p-3 dark:border-zinc-800">
        <div className="flex gap-2">
          <Textarea rows={1} className="min-h-0 flex-1" value={runInput} onChange={(e) => setRunInput(e.target.value)} placeholder="Test input, e.g. “I was charged twice this month”" />
          <Button onClick={run} disabled={running || !runInput.trim()}>
            {running ? <Spinner size={14} /> : <Play size={14} />} Run
          </Button>
        </div>
        {result && (
          <div className="mt-2 flex items-start gap-2 text-sm">
            {result.error ? <Badge color="red">failed</Badge> : <Badge color="green">result</Badge>}
            <pre className="max-h-32 flex-1 overflow-auto whitespace-pre-wrap">{result.error || result.output || "—"}</pre>
            {result.run_id && (
              <Link href={`/runs/${result.run_id}`} className="shrink-0 text-xs text-indigo-600 hover:underline">
                trace
              </Link>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export function WorkflowEditor() {
  return (
    <ReactFlowProvider>
      <Editor />
    </ReactFlowProvider>
  );
}
