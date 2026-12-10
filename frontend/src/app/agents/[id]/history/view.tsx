"use client";

import { RotateCcw } from "lucide-react";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AgentNav } from "@/components/AgentNav";
import { useLibraryChanged } from "@/components/BuilderPanel";
import { Badge, Button, Card, ErrorText, PageHeader } from "@/components/ui";
import { Agent, AgentVersion, api } from "@/lib/api";
import { fmtTime } from "@/lib/format";

const show = (v: unknown) => {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "string") return v;
  return JSON.stringify(v, null, 2);
};

export function HistoryView() {
  const { id } = useParams<{ id: string }>();
  const [agent, setAgent] = useState<Agent | null>(null);
  const [versions, setVersions] = useState<AgentVersion[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.getAgent(id).then(setAgent).catch((e) => setError(e.message));
    api.listVersions(id).then(setVersions).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => {
    load();
  }, [load]);
  useLibraryChanged(load);

  const restore = async (v: number) => {
    if (!confirm(`Restore version ${v}? The current configuration is kept as a version too, so you can undo this.`)) return;
    try {
      await api.restoreVersion(id, v);
      load();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <div className="mx-auto max-w-5xl p-6 md:p-10">
      <PageHeader title={agent ? `History · ${agent.name}` : "History"} subtitle="Every saved change to this agent. Compare any version with the current one and restore it." />
      <div className="mb-6">
        <AgentNav agentId={id} active="history" />
      </div>
      <ErrorText error={error} />
      <div className="space-y-3">
        {versions?.map((v, i) => (
          <Card key={v.version} className="p-0">
            <div className="flex flex-wrap items-center gap-2 px-4 py-3">
              <span className="font-semibold">v{v.version}</span>
              {i === 0 && <Badge color="green">current</Badge>}
              <span className="text-sm text-zinc-600 dark:text-zinc-400">{v.note}</span>
              <span className="ml-auto text-xs text-zinc-500">{fmtTime(v.created_at)}</span>
              {i > 0 && (
                <Button variant="secondary" className="px-2.5 py-1 text-xs" onClick={() => restore(v.version)}>
                  <RotateCcw size={12} /> Restore
                </Button>
              )}
            </div>
            {i > 0 && v.changes_vs_current.length > 0 && (
              <details className="border-t border-zinc-100 px-4 py-2 dark:border-zinc-800">
                <summary className="cursor-pointer text-xs text-zinc-500">
                  {v.changes_vs_current.length} field{v.changes_vs_current.length > 1 ? "s" : ""} differ from current: {v.changes_vs_current.map((c) => c.field).join(", ")}
                </summary>
                <div className="mt-2 space-y-3">
                  {v.changes_vs_current.map((c) => (
                    <div key={c.field}>
                      <div className="mb-1 text-xs font-medium">{c.field}</div>
                      <div className="grid gap-2 md:grid-cols-2">
                        <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-red-50 p-2 text-xs dark:bg-red-950/40">{show(c.before)}</pre>
                        <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-emerald-50 p-2 text-xs dark:bg-emerald-950/40">{show(c.after)}</pre>
                      </div>
                    </div>
                  ))}
                  <p className="text-[11px] text-zinc-500">Left: this version · right: current</p>
                </div>
              </details>
            )}
          </Card>
        ))}
        {versions?.length === 0 && <p className="text-sm text-zinc-500">No versions recorded yet — they are created on the next save.</p>}
      </div>
    </div>
  );
}
