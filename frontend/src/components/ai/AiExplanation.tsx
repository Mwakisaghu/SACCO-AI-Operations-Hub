import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useState } from "react";
import { Alert, Badge, Button, Spinner } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { type AiAnalysis, type AiStatus, PERM } from "@/lib/types";
import { formatDateTime } from "@/lib/utils";

const LIKELIHOOD = { low: "neutral", medium: "warning", high: "info" } as const;

/** Generic panel: runs one agent AI task for one subject and shows the latest answer.
 *  AI output is shown as assistance only; nothing here changes any data. */
export function AiExplanation({ agent, task, subjectType, subjectId, buttonLabel, classificationLabel }: {
  agent: string; task: string; subjectType: string; subjectId: string; buttonLabel: string;
  classificationLabel?: (code: string) => string;
}) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const allowed = can(PERM.AI_USE);
  const status = useQuery({ queryKey: ["ai-status"], queryFn: () => api.get<AiStatus>("/api/v1/ai/status"), enabled: allowed,
    staleTime: 60_000 });
  const history = useQuery({
    queryKey: ["ai-analyses", subjectType, subjectId],
    queryFn: () => api.get<AiAnalysis[]>(`/api/v1/ai/analyses?subject_type=${encodeURIComponent(subjectType)}&subject_id=${subjectId}`),
    enabled: allowed,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!allowed) return null;
  const latest = history.data?.[0];
  const label = (id: string) => latest?.labels[id] ?? id.slice(0, 8);

  const run = async () => {
    setBusy(true); setError(null);
    try {
      await api.post<AiAnalysis>(`/api/v1/ai/tasks/${agent}/${task}`, { subject_id: subjectId });
      await qc.invalidateQueries({ queryKey: ["ai-analyses", subjectType, subjectId] });
    } catch (e) { setError(e instanceof ApiError ? e.message : "AI assistance failed"); }
    finally { setBusy(false); }
  };

  const ids = (list: string[]) => list.length > 0 && (
    <div className="mt-0.5 flex flex-wrap gap-1">{list.map((id) => <Badge key={id} tone="neutral" title={id}>{label(id)}</Badge>)}</div>);

  return (
    <section aria-label="AI assistance" className="rounded-md border border-border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="inline-flex items-center gap-1 font-medium"><Sparkles className="h-4 w-4" />AI assistance</h3>
        {status.data?.available && (
          <Button size="sm" variant="outline" loading={busy} onClick={run}>{latest ? "Explain again" : buttonLabel}</Button>)}
      </div>
      {status.isLoading && <Spinner />}
      {status.data && !status.data.available && (
        <p className="mt-1 text-sm text-muted-foreground">Not available: {status.data.reason} Everything else works as normal.</p>)}
      {error && <Alert tone="danger" className="mt-2">{error}</Alert>}
      {latest && (
        <div className="mt-2 space-y-3 text-sm">
          <p className="text-xs text-muted-foreground">
            {formatDateTime(latest.created_at)} · {latest.model ?? latest.provider} · {latest.disclaimer}
          </p>
          {latest.stale && <Alert tone="info">This item has changed since this explanation was written. Explain again for an up-to-date answer.</Alert>}
          {latest.status === "failed" ? <Alert tone="warning">{latest.error}</Alert> : latest.output && (
            <>
              <p>{latest.output.summary}</p>
              {latest.warnings.map((w) => <Alert key={w} tone="warning">{w}</Alert>)}
              {latest.output.facts.length > 0 && <div><h4 className="font-medium">Facts from the data</h4>
                <ul className="ml-4 list-disc space-y-1">{latest.output.facts.map((f, i) => <li key={i}>{f.statement}{ids(f.transaction_ids)}</li>)}</ul></div>}
              {latest.output.hypotheses.length > 0 && <div><h4 className="font-medium">Possible explanations (not verified)</h4>
                <ul className="ml-4 list-disc space-y-1">{latest.output.hypotheses.map((h, i) => (
                  <li key={i}><Badge tone={LIKELIHOOD[h.likelihood]}>{h.likelihood}</Badge> {h.statement}{ids(h.transaction_ids)}</li>))}</ul></div>}
              {latest.output.missing_evidence.length > 0 && <div><h4 className="font-medium">Evidence that would settle it</h4>
                <ul className="ml-4 list-disc">{latest.output.missing_evidence.map((m, i) => <li key={i}>{m}</li>)}</ul></div>}
              {latest.output.suggested_actions.length > 0 && <div><h4 className="font-medium">Suggested next steps</h4>
                <ul className="ml-4 list-disc">{latest.output.suggested_actions.map((m, i) => <li key={i}>{m}</li>)}</ul></div>}
              {latest.output.suggested_classification && (
                <p className="text-xs">Suggested classification: <b>{classificationLabel?.(latest.output.suggested_classification) ?? latest.output.suggested_classification}</b> (a suggestion only; change it yourself if you agree)</p>)}
            </>
          )}
        </div>
      )}
    </section>
  );
}
