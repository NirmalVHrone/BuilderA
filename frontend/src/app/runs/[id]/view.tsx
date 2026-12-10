"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { TraceView } from "@/components/TraceView";
import { Badge, ErrorText, PageHeader, Spinner } from "@/components/ui";
import { api, Run } from "@/lib/api";
import { fmtTime } from "@/lib/format";

export function RunView() {
  const { id } = useParams<{ id: string }>();
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => api.getRun(id).then(setRun).catch((e) => setError(e.message)), [id]);
  useEffect(() => {
    load();
  }, [load]);
  useEffect(() => {
    if (run?.status !== "running") return;
    const t = setTimeout(load, 1500);
    return () => clearTimeout(t);
  }, [run, load]);

  return (
    <div className="mx-auto max-w-6xl p-6 md:p-10">
      <Link href={run ? `/runs?agent=${run.agent_id}` : "/runs"} className="mb-4 inline-flex items-center gap-1 text-sm text-zinc-500 hover:text-zinc-800">
        <ArrowLeft size={14} /> Runs
      </Link>
      <ErrorText error={error} />
      {!run && !error && <Spinner />}
      {run && (
        <>
          <PageHeader
            title={`Run · ${run.agent_name}`}
            subtitle={`${fmtTime(run.started_at)} · ${run.kind}${run.model ? ` · ${run.model}` : ""}`}
            actions={<Badge color={run.status === "ok" ? "green" : run.status === "error" ? "red" : "amber"}>{run.status}</Badge>}
          />
          <TraceView run={run} />
        </>
      )}
    </div>
  );
}
