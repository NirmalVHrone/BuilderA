import { Suspense } from "react";
import { Spinner } from "@/components/ui";
import { KnowledgeDetailPage } from "./view";

export default function Page() {
  return (
    <Suspense fallback={<div className="p-10"><Spinner /></div>}>
      <KnowledgeDetailPage />
    </Suspense>
  );
}
