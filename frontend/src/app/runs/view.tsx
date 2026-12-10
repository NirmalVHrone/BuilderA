"use client";

import { Activity } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AgentNav } from "@/components/AgentNav";
import { Badge, Card, EmptyState, ErrorText, PageHeader, Select } from "@/components/ui";
import { Agent, api, Run } from "@/lib/api";
import { fmtCost, fmtMs, fmtTime, fmtTokens } from "@/lib/format";

type Stats = Awaited<ReturnType<typeof api.runStats>>;

const KINDS = ["", "chat", "builder", "eval", "judge", "api", "trigger", "workflow"];

export function RunsView() {
  const params = useSearchParams();
  const router = useRouter();
  const agentId = params.get("agent") ?? "";
  const kind = params.get("kind") ?? "";
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.listRuns({ agent_id: agentId || undefined, kind: kind || undefined, limit: 200 }).then(setRuns).catch((e) => setError(e.message));
    api.runStats(agentId || undefined).then(setStats).catch(() => {});
  }, [agentId, kind]);

  useEffect(() => {
    load();
    api.listAgents().then(setAgents).catch(() => {});
  }, [load]);

  // refresh while something is still running
  useEffect(() => {
    if (!runs?.some((r) => r.status === "running")) return;
    const t = setTimeout(load, 2000);
    return () => clearTimeout(t);
  }, [runs, load]);

  const setFilter = (key: string, value: string) => {
    const next = new URLSearchParams(params.toString());
    if (value) next.set(key, value);
    else next.delete(key);
    router.replace(`/runs?${next}`);
  };

  const agent = agents.find((a) => a.id === agentId);
  const tiles: [string, string][] = stats
    ? [
        ["Runs", String(stats.runs)],
        ["Errors", String(stats.errors)],
        ["Avg duration", fmtMs(stats.avg_duration_ms)],
        ["Tokens", `${fmtTokens(stats.input_tokens)} in · ${fmtTokens(stats.output_tokens)} out`],
        ["Cost", fmtCost(stats.cost_usd)],
      ]
    : [];

  return (
    <div className="mx-auto max-w-6xl p-6 md:p-10">
      <PageHeader title={agent ? `Runs · ${agent.name}` : "Runs"} subtitle="Every agent run with its steps, tokens, cost and errors." />
      {agent && (
        <div className="mb-6">
          <AgentNav agentId={agent.id} active="runs" />
        </div>
      )}
      <ErrorText error={error} />
      <div className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-5">
        {tiles.map(([k, v]) => (
          <Card key={k} className="px-4 py-3">
            <div className="text-[11px] uppercase tracking-wide text-zinc-500">{k}</div>
            <div className="mt-0.5 text-lg font-semibold tabular-nums">{v}</div>
          </Card>
        ))}
      </div>
      <div className="mb-4 flex flex-wrap gap-2">
        <Select className="w-auto" value={agentId} onChange={(e) => setFilter("agent", e.target.value)} aria-label="Filter by agent">
          <option value="">All agents</option>
          <option value="__builder__">Builder Assistant</option>
          {agents.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </Select>
        <Select className="w-auto" value={kind} onChange={(e) => setFilter("kind", e.target.value)} aria-label="Filter by kind">
          {KINDS.map((k) => (
            <option key={k} value={k}>
              {k ? k : "All kinds"}
            </option>
          ))}
        </Select>
      </div>
      {runs?.length === 0 && <EmptyState icon={<Activity size={36} />} title="No runs yet" body="Runs appear here as soon as an agent answers a message, an eval runs, or the API is called." />}
      {runs && runs.length > 0 && (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-sm">
            <thead className="border-b border-zinc-200 text-left text-[11px] uppercase tracking-wide text-zinc-500 dark:border-zinc-800">
              <tr>
                {["When", "Agent", "Kind", "Input", "Status", "Duration", "Tokens", "Cost"].map((h) => (
                  <th key={h} className="px-3 py-2 font-medium">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id} className="border-b border-zinc-100 last:border-0 hover:bg-zinc-50 dark:border-zinc-800 dark:hover:bg-zinc-900">
                  <td className="whitespace-nowrap px-3 py-2 text-zinc-500">
                    <Link href={`/runs/${r.id}`} className="hover:underline">
                      {fmtTime(r.started_at)}
                    </Link>
                  </td>
                  <td className="max-w-40 truncate px-3 py-2">{r.agent_name}</td>
                  <td className="px-3 py-2">
                    <Badge>{r.kind}</Badge>
                  </td>
                  <td className="max-w-72 truncate px-3 py-2">
                    <Link href={`/runs/${r.id}`} className="hover:underline">
                      {r.input || "–"}
                    </Link>
                  </td>
                  <td className="px-3 py-2">
                    <Badge color={r.status === "ok" ? "green" : r.status === "error" ? "red" : "amber"}>{r.status}</Badge>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2 tabular-nums">{fmtMs(r.duration_ms)}</td>
                  <td className="whitespace-nowrap px-3 py-2 tabular-nums">{fmtTokens(r.input_tokens + r.output_tokens)}</td>
                  <td className="whitespace-nowrap px-3 py-2 tabular-nums">{fmtCost(r.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
