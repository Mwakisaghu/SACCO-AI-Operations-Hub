import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Can, EmptyState, ErrorState } from "@/components/common";
import { Alert, Badge, Button, Dialog, DialogContent, Field, Input, NativeSelect, Spinner, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import { CheckCircle2 } from "lucide-react";
import { FR_API } from "../api";
import { FR, type FrException } from "../types";
import { Amount, SeverityBadge } from "./common";

/** Validation exceptions of one run. They explain figures; reviewing one records a note, it never changes a figure. */
export function ExceptionsPanel({ runId, onAccount }: { runId: string; onAccount?: (accountNo: string) => void }) {
  const [severity, setSeverity] = useState("");
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [reviewing, setReviewing] = useState<FrException | null>(null);
  const params = new URLSearchParams();
  if (severity) params.set("severity", severity);
  if (status) params.set("review_status", status);
  if (search.trim()) params.set("search", search.trim());
  const q = useQuery({ queryKey: ["fr-exceptions", runId, params.toString()],
    queryFn: () => api.get<FrException[]>(`${FR_API}/runs/${runId}/exceptions?${params.toString()}`) });
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Severity" htmlFor="exc-sev"><NativeSelect id="exc-sev" value={severity} onChange={(e) => setSeverity(e.target.value)}>
          <option value="">All</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></NativeSelect></Field>
        <Field label="Review" htmlFor="exc-st"><NativeSelect id="exc-st" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All</option><option value="open">Open</option><option value="reviewed">Reviewed</option></NativeSelect></Field>
        <Field label="Search" htmlFor="exc-q"><Input id="exc-q" placeholder="Account or text" value={search} onChange={(e) => setSearch(e.target.value)} /></Field>
      </div>
      {q.isLoading && <Spinner />}
      {q.isError && <ErrorState error={q.error} />}
      {q.data && q.data.length === 0 && <EmptyState icon={CheckCircle2} title="No exceptions match">Nothing to investigate with these filters.</EmptyState>}
      <ul className="space-y-2">
        {q.data?.map((e) => (
          <li key={e.id} className="rounded-md border border-border bg-card p-3 text-sm">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <SeverityBadge s={e.severity} /><Badge tone="neutral">{e.category_label}</Badge>
                <span className="font-medium">{e.title}</span>
              </div>
              <div className="flex items-center gap-2">
                {e.amount && <Amount v={e.amount} strong />}
                {e.review_status === "reviewed" ? <Badge tone="success">Reviewed</Badge> : <Badge tone="neutral">Open</Badge>}
                <Can perm={FR.EXCEPTION_REVIEW}><Button size="sm" variant="outline" onClick={() => setReviewing(e)}>Review</Button></Can>
              </div>
            </div>
            <p className="mt-1 text-muted-foreground">{e.description}</p>
            <div className="mt-1 flex flex-wrap gap-3 text-xs text-muted-foreground">
              {e.account_no && (onAccount ? <button type="button" className="underline" onClick={() => onAccount(e.account_no!)}>Account {e.account_no}</button> : <span>Account {e.account_no}</span>)}
              {e.line_code && <span>Line {e.line_code}</span>}
              {e.source_refs.some((r) => r.row) && <span>Source rows {e.source_refs.filter((r) => r.row).map((r) => r.row).join(", ")}</span>}
            </div>
            {e.steps.length > 0 && <ul className="ml-4 mt-1 list-disc text-xs">{e.steps.map((s) => <li key={s}>{s}</li>)}</ul>}
            {e.review_note && <p className="mt-1 text-xs">Note by {e.reviewed_by} ({formatDateTime(e.reviewed_at)}): {e.review_note}</p>}
          </li>))}
      </ul>
      {reviewing && <ReviewDialog runId={runId} exc={reviewing} onClose={() => setReviewing(null)} />}
    </div>
  );
}

function ReviewDialog({ runId, exc, onClose }: { runId: string; exc: FrException; onClose: () => void }) {
  const qc = useQueryClient();
  const [note, setNote] = useState(exc.review_note ?? "");
  const [status, setStatus] = useState<"open" | "reviewed">(exc.review_status === "open" ? "reviewed" : "open");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent title="Review exception" description={exc.title}>
        <div className="space-y-3">
          <Field label="Status" htmlFor="rv-st"><NativeSelect id="rv-st" value={status} onChange={(e) => setStatus(e.target.value as "open" | "reviewed")}>
            <option value="reviewed">Reviewed</option><option value="open">Open</option></NativeSelect></Field>
          <Field label="Note (recorded in the audit trail)" htmlFor="rv-note"><Textarea id="rv-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} /></Field>
          <p className="text-xs text-muted-foreground">Reviewing records what was found. To change a figure, correct the data or the mapping and generate a new run.</p>
          {error && <Alert tone="danger">{error}</Alert>}
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={onClose}>Cancel</Button>
            <Button loading={busy} onClick={async () => {
              setBusy(true); setError(null);
              try {
                await api.post(`${FR_API}/runs/${runId}/exceptions/${exc.id}/review`, { status, note });
                await qc.invalidateQueries({ queryKey: ["fr-exceptions", runId] });
                onClose();
              } catch (e) { setError(e instanceof ApiError ? e.message : "Could not save"); } finally { setBusy(false); }
            }}>Save</Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
