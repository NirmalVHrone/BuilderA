"use client";

import { Plus, Trash2, Workflow as WorkflowIcon } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Badge, Button, Card, EmptyState, ErrorText, PageHeader } from "@/components/ui";
import { api, Workflow } from "@/lib/api";
import { fmtTime } from "@/lib/format";

export default function WorkflowsPage() {
  const router = useRouter();
  const [items, setItems] = useState<Workflow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = () => api.listWorkflows().then(setItems).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  const create = async () => {
    try {
      const w = await api.createWorkflow({ name: "Untitled workflow" });
      router.push(`/workflows/${w.id}`);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const newButton = (
    <Button onClick={create}>
      <Plus size={16} /> New workflow
    </Button>
  );

  return (
    <div className="mx-auto max-w-6xl p-6 md:p-10">
      <PageHeader title="Workflows" subtitle="Chain agents, prompts, routers and conditions into a flow — e.g. classify a request, send it to the right agent, then polish the reply." actions={newButton} />
      <ErrorText error={error} />
      {items?.length === 0 && <EmptyState icon={<WorkflowIcon size={36} />} title="No workflows yet" body="Draw a flow of steps on a canvas and run it with one input." action={newButton} />}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {items?.map((w) => (
          <Card key={w.id} className="flex flex-col">
            <Link href={`/workflows/${w.id}`} className="flex-1">
              <div className="flex items-center gap-2">
                <WorkflowIcon size={18} className="text-indigo-600" />
                <h3 className="truncate font-semibold">{w.name}</h3>
              </div>
              <p className="mt-2 text-xs text-zinc-500">Edited {fmtTime(w.updated_at)}</p>
            </Link>
            <div className="mt-4 flex items-center gap-1.5">
              <Badge>{w.nodes.length} steps</Badge>
              <Button variant="danger" className="ml-auto px-2" aria-label="Delete" onClick={() => confirm(`Delete “${w.name}”?`) && api.deleteWorkflow(w.id).then(load)}>
                <Trash2 size={15} />
              </Button>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
