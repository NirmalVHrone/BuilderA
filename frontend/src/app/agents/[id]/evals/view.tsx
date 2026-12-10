"use client";

import { CheckCircle2, FlaskConical, Play, Plus, Trash2, XCircle } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { AgentNav } from "@/components/AgentNav";
import { BuildWithAIButton, useLibraryChanged } from "@/components/BuilderPanel";
import { Badge, Button, Card, cn, EmptyState, ErrorText, Label, PageHeader, Select, Spinner, Textarea } from "@/components/ui";
import { Agent, api, EvalCase, EvalCheck, EvalRun } from "@/lib/api";
import { fmtCost, fmtMs, fmtTime } from "@/lib/format";

const CHECKS: { value: EvalCheck; label: string; hint: string }[] = [
  { value: "judge", label: "AI judge", hint: "Criteria a good answer meets, e.g. “States 12 days and mentions the medical certificate”" },
  { value: "contains", label: "Contains", hint: "Text that must appear (one per line)" },
  { value: "not_contains", label: "Does not contain", hint: "Text that must NOT appear (one per line)" },
  { value: "regex", label: "Matches regex", hint: "A regular expression, e.g. \\b12\\b" },
];

const EMPTY_CASE = { input: "", expected: "", check: "judge" as EvalCheck };

export function EvalsView() {
  const { id } = useParams<{ id: string }>();
  const [agent, setAgent] = useState<Agent | null>(null);
  const [cases, setCases] = useState<EvalCase[] | null>(null);
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [selected, setSelected] = useState<EvalRun | null>(null);
  const [draft, setDraft] = useState(EMPTY_CASE);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.getAgent(id).then(setAgent).catch((e) => setError(e.message));
    api.listEvalCases(id).then(setCases).catch((e) => setError(e.message));
    api.listEvalRuns(id).then((r) => {
      setRuns(r);
      setSelected((cur) => (cur ? r.find((x) => x.id === cur.id) ?? r[0] ?? null : r[0] ?? null));
    });
  }, [id]);
  useEffect(() => {
    load();
  }, [load]);
  useLibraryChanged(load);

  // poll while an eval run is in progress
  const running = runs.some((r) => r.status === "running");
  useEffect(() => {
    if (!running) return;
    const t = setTimeout(load, 1500);
    return () => clearTimeout(t);
  }, [running, runs, load]);

  const addCase = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api.addEvalCases(id, [draft]);
      setDraft({ ...EMPTY_CASE, check: draft.check });
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const run = async () => {
    setError(null);
    try {
      const r = await api.runEvals(id);
      setSelected(r);
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const hint = CHECKS.find((c) => c.value === draft.check)?.hint;

  return (
    <div className="mx-auto max-w-6xl p-6 md:p-10">
      <PageHeader
        title={agent ? `Evals · ${agent.name}` : "Evals"}
        subtitle="Test questions with expected outcomes. Run them after every change to catch regressions."
        actions={
          <>
            <BuildWithAIButton page="agents" label="Write tests with AI" />
            <Button onClick={run} disabled={running || !cases?.length}>
              {running ? <Spinner size={14} /> : <Play size={14} />} Run all ({cases?.length ?? 0})
            </Button>
          </>
        }
      />
      <div className="mb-6">
        <AgentNav agentId={id} active="evals" />
      </div>
      <ErrorText error={error} />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div className="space-y-4">
          <Card className="space-y-3">
            <h2 className="font-semibold">Add a test case</h2>
            <form onSubmit={addCase} className="space-y-3">
              <div>
                <Label>User message</Label>
                <Textarea rows={2} className="min-h-0" required value={draft.input} onChange={(e) => setDraft({ ...draft, input: e.target.value })} placeholder="How many sick days do I get?" />
              </div>
              <div>
                <Label>Check</Label>
                <Select value={draft.check} onChange={(e) => setDraft({ ...draft, check: e.target.value as EvalCheck })}>
                  {CHECKS.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <Label hint={hint}>Expected</Label>
                <Textarea rows={2} className="min-h-0" value={draft.expected} onChange={(e) => setDraft({ ...draft, expected: e.target.value })} />
              </div>
              <div className="flex justify-end">
                <Button type="submit" disabled={!draft.input.trim()}>
                  <Plus size={14} /> Add case
                </Button>
              </div>
            </form>
          </Card>

          <Card className="p-0">
            <div className="border-b border-zinc-200 px-4 py-3 font-semibold dark:border-zinc-800">Test cases ({cases?.length ?? 0})</div>
            {cases?.length === 0 && <p className="p-4 text-sm text-zinc-500">No cases yet. Add one above, or ask the Builder Assistant to write a test set.</p>}
            {cases?.map((c) => (
              <div key={c.id} className="flex gap-3 border-b border-zinc-100 px-4 py-3 last:border-0 dark:border-zinc-800">
                <div className="min-w-0 flex-1">
                  <p className="text-sm">{c.input}</p>
                  <p className="mt-1 text-xs text-zinc-500">
                    <Badge>{CHECKS.find((x) => x.value === c.check)?.label}</Badge> <span className="whitespace-pre-wrap">{c.expected || "—"}</span>
                  </p>
                </div>
                <Button variant="danger" className="px-2" aria-label="Delete case" onClick={() => api.deleteEvalCase(c.id).then(load)}>
                  <Trash2 size={14} />
                </Button>
              </div>
            ))}
          </Card>
        </div>

        <div className="space-y-4">
          {runs.length === 0 ? (
            <EmptyState icon={<FlaskConical size={36} />} title="No eval runs yet" body="Add a few test cases and click “Run all”." />
          ) : (
            <>
              <div className="flex flex-wrap gap-2">
                {runs.slice(0, 8).map((r) => (
                  <button
                    key={r.id}
                    onClick={() => setSelected(r)}
                    className={cn(
                      "rounded-lg border px-3 py-1.5 text-left text-xs",
                      selected?.id === r.id ? "border-indigo-500 bg-indigo-50/60 dark:bg-indigo-950/40" : "border-zinc-200 dark:border-zinc-800",
                    )}
                  >
                    <div className="font-semibold tabular-nums">
                      {r.status === "running" ? `${r.results.length}/${r.total}…` : `${r.passed}/${r.total} passed`}
                    </div>
                    <div className="text-zinc-500">
                      v{r.agent_version} · {fmtTime(r.started_at)}
                    </div>
                  </button>
                ))}
              </div>
              {selected && (
                <Card className="p-0">
                  <div className="flex flex-wrap items-center gap-2 border-b border-zinc-200 px-4 py-3 dark:border-zinc-800">
                    <span className="font-semibold">
                      {selected.passed}/{selected.total} passed
                    </span>
                    <div className="h-2 w-32 overflow-hidden rounded bg-zinc-200 dark:bg-zinc-800">
                      <div className="h-full bg-emerald-500" style={{ width: `${selected.total ? (selected.passed / selected.total) * 100 : 0}%` }} />
                    </div>
                    {selected.status === "running" && <Spinner size={14} />}
                    <span className="ml-auto text-xs text-zinc-500">
                      agent v{selected.agent_version} · {fmtCost(selected.cost_usd)}
                    </span>
                  </div>
                  {selected.error && <p className="px-4 py-2 text-sm text-red-600">{selected.error}</p>}
                  {selected.results.map((r) => (
                    <details key={r.case_id + r.run_id} className="border-b border-zinc-100 px-4 py-3 last:border-0 dark:border-zinc-800">
                      <summary className="flex cursor-pointer items-start gap-2 text-sm">
                        {r.passed ? <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-emerald-600" /> : <XCircle size={16} className="mt-0.5 shrink-0 text-red-600" />}
                        <span className="min-w-0 flex-1">
                          {r.input}
                          <span className="block text-xs text-zinc-500">{r.reason}</span>
                        </span>
                        <span className="shrink-0 text-xs tabular-nums text-zinc-500">{fmtMs(r.duration_ms)}</span>
                      </summary>
                      <div className="mt-2 space-y-2 pl-6 text-xs">
                        <div>
                          <div className="mb-0.5 font-medium text-zinc-500">Answer</div>
                          <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded bg-zinc-50 p-2 dark:bg-zinc-900">{r.output || "—"}</pre>
                        </div>
                        <div className="text-zinc-500">
                          Expected ({r.check}): <span className="whitespace-pre-wrap">{r.expected || "—"}</span> ·{" "}
                          <Link href={`/runs/${r.run_id}`} className="text-indigo-600 hover:underline">
                            trace
                          </Link>
                        </div>
                      </div>
                    </details>
                  ))}
                  {selected.status === "running" && selected.results.length < selected.total && (
                    <p className="px-4 py-3 text-sm text-zinc-500">
                      Running case {selected.results.length + 1} of {selected.total}…
                    </p>
                  )}
                </Card>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
