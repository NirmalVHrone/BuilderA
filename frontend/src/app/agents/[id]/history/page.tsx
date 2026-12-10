import { Suspense } from "react";
import { Spinner } from "@/components/ui";
import { HistoryView } from "./view";

export default function Page() {
  return (
    <Suspense fallback={<div className="p-10"><Spinner /></div>}>
      <HistoryView />
    </Suspense>
  );
}
