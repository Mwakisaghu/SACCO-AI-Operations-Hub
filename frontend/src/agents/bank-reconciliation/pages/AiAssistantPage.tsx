import { useQuery } from "@tanstack/react-query";
import { Bot } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { EmptyState, ErrorState, PageHeader } from "@/components/common";
import { useAiStatus } from "@/components/ai/useAi";
import { Badge, Card, CardContent, Field, NativeSelect, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import type { Reconciliation } from "@/lib/types";
import { formatDate } from "@/lib/utils";
import { BR_API, brPath } from "../api";
import { ReconciliationAi } from "../components/ReconciliationAi";
import { RECON_STATUS } from "./ReconciliationsPage";

export function AiAssistantPage() {
  const { status } = useAiStatus();
  const recs = useQuery({ queryKey: ["reconciliations", ""], queryFn: () => api.get<Reconciliation[]>(`${BR_API}/reconciliations`) });
  const [chosen, setChosen] = useState("");
  const list = [...(recs.data ?? [])].sort((a, b) => b.period_end.localeCompare(a.period_end) || a.bank_account.bank_name.localeCompare(b.bank_account.bank_name));
  const rec = list.find((r) => r.id === chosen) ?? list[0];
  const s = status.data;
  return (
    <div className="space-y-6">
      <PageHeader title="AI Assistant" description="Summaries, management commentary, long-outstanding analysis and questions about a reconciliation. The AI explains the figures; it never changes them." />
      <Card><CardContent className="flex flex-wrap items-center gap-3 pt-6 text-sm">
        <span className="font-medium">Status:</span>
        {status.isLoading ? <Spinner /> : s?.available ? <Badge tone="success">Available</Badge> : <Badge tone="neutral">Not available</Badge>}
        {s && <span className="text-muted-foreground">{s.available ? `${s.provider}${s.model ? ` · ${s.model}` : ""}` : s.reason}</span>}
      </CardContent></Card>
      {recs.isLoading && <Spinner />}
      {recs.isError && <ErrorState error={recs.error} />}
      {recs.data && list.length === 0 && (
        <EmptyState icon={Bot} title="No reconciliations yet">Create a reconciliation and run matching, then come back here. <Link className="underline" to={brPath("/reconciliations")}>Reconciliations</Link></EmptyState>)}
      {rec && (
        <>
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Reconciliation" htmlFor="ai-rec" className="min-w-[18rem]">
              <NativeSelect id="ai-rec" value={rec.id} onChange={(e) => setChosen(e.target.value)}>
                {list.map((r) => (
                  <option key={r.id} value={r.id}>{r.bank_account.bank_name} · {r.bank_account.account_name} · {formatDate(r.period_start)} – {formatDate(r.period_end)} · {RECON_STATUS[r.status].label}</option>))}
              </NativeSelect>
            </Field>
            <Link className="pb-2 text-sm underline" to={brPath(`/reconciliations/${rec.id}`)}>Open the workspace</Link>
          </div>
          <ReconciliationAi key={rec.id} rec={rec} />
        </>)}
    </div>
  );
}
