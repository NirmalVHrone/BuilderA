"use client";

import { AgentForm } from "@/components/AgentForm";
import { PageHeader } from "@/components/ui";

export default function NewAgentPage() {
  return (
    <div className="mx-auto max-w-4xl p-6 md:p-10">
      <PageHeader title="New agent" subtitle="Name your agent, then choose what it knows and what it can do." />
      <AgentForm />
    </div>
  );
}
