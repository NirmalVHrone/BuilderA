"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { AgentForm } from "@/components/AgentForm";
import { AgentNav } from "@/components/AgentNav";
import { ErrorText, PageHeader, Spinner } from "@/components/ui";
import { Agent, api } from "@/lib/api";

export function EditAgentPage() {
  const { id } = useParams<{ id: string }>();
  const [agent, setAgent] = useState<Agent | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.getAgent(id).then(setAgent).catch((e) => setError(e.message));
  }, [id]);

  return (
    <div className="mx-auto max-w-4xl p-6 md:p-10">
      <PageHeader title={agent ? `Edit ${agent.name}` : "Edit agent"} />
      <div className="mb-6">
        <AgentNav agentId={id} active="edit" />
      </div>
      <ErrorText error={error} />
      {agent ? <AgentForm agent={agent} /> : !error && <Spinner />}
    </div>
  );
}
