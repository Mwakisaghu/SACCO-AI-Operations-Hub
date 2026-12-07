import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquare } from "lucide-react";
import { type ReactNode, useState } from "react";
import { AiExplanation } from "@/components/ai/AiExplanation";
import { Can, ConfirmDialog, EmptyState, ErrorState } from "@/components/common";
import {
  Alert, Badge, Button, DialogContent, Dialog, Field, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR, Textarea,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import {
  BR, type ExceptionStatus, type MatchType, type ReconException, type ReconMeta, type ReviewStatus,
} from "@/lib/types";
import { cn, formatDate, formatDateTime, formatMoney } from "@/lib/utils";
import { BR_API } from "../api";
import { DocumentsPanel } from "./Documents";

type Tone = "neutral" | "success" | "warning" | "danger" | "info";

export const MATCH_TYPE: Record<MatchType, { label: string; tone: Tone }> = {
  exact: { label: "Exact match", tone: "success" },
  suggested: { label: "Suggested match", tone: "warning" },
  group: { label: "Group match", tone: "info" },
  manual: { label: "Manual match", tone: "info" },
};
export const REVIEW: Record<ReviewStatus, { label: string; tone: Tone }> = {
  auto: { label: "Confirmed by rule", tone: "success" },
  pending: { label: "Awaiting review", tone: "warning" },
  confirmed: { label: "Manually confirmed", tone: "success" },
  rejected: { label: "Rejected match", tone: "neutral" },
  reversed: { label: "Reversed", tone: "danger" },
};
export const EXC_STATUS: Record<ExceptionStatus, { label: string; tone: Tone }> = {
  open: { label: "Open", tone: "warning" },
  resolved: { label: "Resolved", tone: "success" },
  cleared: { label: "Matched since", tone: "neutral" },
};
const CLASS_TONE: Record<string, Tone> = {
  deposit_in_transit: "info", unpresented_payment: "info", prior_period: "warning", bank_charge: "neutral",
  direct_credit: "neutral", direct_debit: "neutral", unidentified: "danger", duplicate_bank: "danger",
  duplicate_book: "danger", amount_discrepancy: "danger", date_discrepancy: "warning", bank_error: "danger",
  cashbook_error: "danger",
};
export const SIDE_LABEL = { bank: "Bank statement", book: "Cashbook" } as const;

export function useReconMeta() {
  return useQuery({ queryKey: ["recon-meta"], queryFn: () => api.get<ReconMeta>(`${BR_API}/reconciliation-meta`),
    staleTime: Infinity });
}

export function ClassBadge({ code, label }: { code: string; label?: string }) {
  const meta = useReconMeta();
  const text = label ?? meta.data?.classifications.find((c) => c.code === code)?.label ?? code;
  return <Badge tone={CLASS_TONE[code] ?? "neutral"}>{text}</Badge>;
}

/** Signed amount in the reconciliation convention: positive = money into the bank. */
export function Amount({ value, className }: { value: string; className?: string }) {
  return <span className={cn("num whitespace-nowrap", value.startsWith("-") && "text-destructive", className)}>
    {formatMoney(value)}</span>;
}

export function Tabs<T extends string>({ value, onChange, tabs }: {
  value: T; onChange: (v: T) => void; tabs: { value: T; label: ReactNode }[];
}) {
  return (
    <div role="tablist" className="flex gap-1 border-b border-border">
      {tabs.map((t) => (
        <button key={t.value} role="tab" aria-selected={value === t.value} type="button" onClick={() => onChange(t.value)}
          className={cn("-mb-px border-b-2 px-4 py-2 text-sm font-medium",
            value === t.value ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Kpi({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: Tone }) {
  return (
    <div className="rounded-lg border border-border bg-card p-4">
      <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className={cn("mt-1 text-2xl font-semibold num", tone === "danger" && "text-destructive",
        tone === "warning" && "text-warning", tone === "success" && "text-success")}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-muted-foreground">{hint}</div>}
    </div>
  );
}

/* Exceptions ---------------------------------------------------------------------------------------- */
export function ExceptionTable({ params, showAccount, emptyText }: {
  params: Record<string, string>; showAccount?: boolean; emptyText?: string;
}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "")).toString();
  const q = useQuery({ queryKey: ["exceptions", qs], queryFn: () => api.get<ReconException[]>(`${BR_API}/exceptions?${qs}`) });
  const [open, setOpen] = useState<string | null>(null);
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorState error={q.error} />;
  const rows = q.data ?? [];
  if (!rows.length) return <EmptyState icon={MessageSquare} title={emptyText ?? "No exceptions"} />;
  return (
    <>
      <div className="overflow-x-auto">
        <Table>
          <THead><TR>
            {showAccount && <TH>Account / period</TH>}
            <TH>Date</TH><TH>Side</TH><TH>Reference</TH><TH>Description</TH><TH className="text-right">Amount</TH>
            <TH>Classification</TH><TH className="text-right">Age</TH><TH>Status</TH>
          </TR></THead>
          <TBody>
            {rows.map((e) => (
              <TR key={e.id} className="cursor-pointer" onClick={() => setOpen(e.id)}>
                {showAccount && <TD className="text-xs">
                  <div className="font-medium">{e.bank_account.bank_name} · {e.bank_account.account_number}</div>
                  <div className="text-muted-foreground">{formatDate(e.period_start)} – {formatDate(e.period_end)}</div>
                </TD>}
                <TD className="whitespace-nowrap">{formatDate(e.date)}</TD>
                <TD className="text-xs">{SIDE_LABEL[e.side]}</TD>
                <TD className="font-mono text-xs">{e.reference ?? "—"}</TD>
                <TD className="max-w-[18rem] truncate" title={e.description ?? ""}>{e.description ?? "—"}</TD>
                <TD className="text-right"><Amount value={e.amount} /></TD>
                <TD>
                  <div className="flex flex-wrap items-center gap-1">
                    <ClassBadge code={e.classification} label={e.classification_label} />
                    {e.manually_classified && <Badge tone="neutral" title="Changed by a reviewer">edited</Badge>}
                    {e.long_outstanding && <Badge tone="danger">long outstanding</Badge>}
                    {e.prior_period && <Badge tone="warning">prior period</Badge>}
                  </div>
                </TD>
                <TD className="text-right num">{e.age_days}d</TD>
                <TD><Badge tone={EXC_STATUS[e.status].tone}>{EXC_STATUS[e.status].label}</Badge></TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </div>
      {open && <ExceptionDialog id={open} onClose={() => setOpen(null)} />}
    </>
  );
}

export function ExceptionDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const qc = useQueryClient();
  const meta = useReconMeta();
  const q = useQuery({ queryKey: ["exception", id], queryFn: () => api.get<ReconException>(`${BR_API}/exceptions/${id}`) });
  const [note, setNote] = useState("");
  const [cls, setCls] = useState("");
  const [action, setAction] = useState<null | "resolve" | "reopen" | "reclassify">(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const e = q.data;
  const refresh = async () => {
    await Promise.all([qc.invalidateQueries({ queryKey: ["exceptions"] }), qc.invalidateQueries({ queryKey: ["exception", id] }),
      qc.invalidateQueries({ queryKey: ["reconciliation"] }), qc.invalidateQueries({ queryKey: ["reconciliations"] }),
      qc.invalidateQueries({ queryKey: ["unmatched"] })]);
  };
  const editable = e && e.is_current_run && e.status !== "cleared" && ["draft", "in_progress"].includes(e.reconciliation_status);

  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent title="Exception" description={e ? `${SIDE_LABEL[e.side]} · ${formatDate(e.date)}` : ""} className="max-w-2xl">
        {q.isLoading && <Spinner />}
        {q.error && <ErrorState error={q.error} />}
        {e && (
          <div className="space-y-4 text-sm">
            <dl className="grid grid-cols-3 gap-x-4 gap-y-2">
              <dt className="text-muted-foreground">Amount</dt><dd className="col-span-2"><Amount value={e.amount} /> <span className="text-xs text-muted-foreground">(+ into bank, − out)</span></dd>
              <dt className="text-muted-foreground">Reference</dt><dd className="col-span-2 font-mono">{e.reference ?? "—"}</dd>
              <dt className="text-muted-foreground">Description</dt><dd className="col-span-2">{e.description ?? "—"}</dd>
              <dt className="text-muted-foreground">Classification</dt>
              <dd className="col-span-2 flex flex-wrap items-center gap-2">
                <ClassBadge code={e.classification} label={e.classification_label} />
                {e.manually_classified && <span className="text-xs text-muted-foreground">
                  system suggested: {meta.data?.classifications.find((c) => c.code === e.system_classification)?.label}</span>}
              </dd>
              <dt className="text-muted-foreground">Why</dt><dd className="col-span-2">{e.reason} <span className="font-mono text-xs text-muted-foreground">[{e.rule}]</span></dd>
              {e.classification_reason && <><dt className="text-muted-foreground">Reviewer reason</dt><dd className="col-span-2">{e.classification_reason}</dd></>}
              <dt className="text-muted-foreground">Status</dt>
              <dd className="col-span-2"><Badge tone={EXC_STATUS[e.status].tone}>{EXC_STATUS[e.status].label}</Badge>
                {e.resolution_reason && <span className="ml-2">{e.resolution_reason}</span>}</dd>
            </dl>
            {!e.is_current_run && <Alert tone="info">This exception belongs to an earlier run and is kept as history.</Alert>}
            {error && <Alert tone="danger">{error}</Alert>}

            {editable && (
              <Can perm={BR.EXCEPTION_MANAGE}>
                <div className="flex flex-wrap items-end gap-2 rounded-md border border-border p-3">
                  <Field label="Change classification" htmlFor="exc-class" className="min-w-[14rem] flex-1">
                    <NativeSelect id="exc-class" value={cls} onChange={(ev) => setCls(ev.target.value)}>
                      <option value="">Choose…</option>
                      {meta.data?.classifications.filter((c) => c.code !== e.classification).map((c) => (
                        <option key={c.code} value={c.code}>{c.label}</option>))}
                    </NativeSelect>
                  </Field>
                  <Button variant="outline" disabled={!cls} onClick={() => setAction("reclassify")}>Reclassify…</Button>
                  {e.status === "open"
                    ? <Button onClick={() => setAction("resolve")}>Mark resolved…</Button>
                    : <Button variant="outline" onClick={() => setAction("reopen")}>Reopen…</Button>}
                </div>
              </Can>
            )}

            <DocumentsPanel recId={e.reconciliation_id} exceptionId={e.id} editable={!!editable} />

            <AiExplanation agent="bank_reconciliation" task="explain_exception" subjectType="bank_reconciliation.exception"
              subjectId={e.id} buttonLabel="Explain with AI"
              classificationLabel={(c) => meta.data?.classifications.find((x) => x.code === c)?.label ?? c} />

            <div>
              <h3 className="mb-2 font-medium">Investigation notes</h3>
              {e.notes?.length ? (
                <ul className="space-y-2">
                  {e.notes.map((n) => (
                    <li key={n.id} className="rounded-md bg-muted/50 p-2">
                      <div className="whitespace-pre-wrap">{n.body}</div>
                      <div className="mt-1 text-xs text-muted-foreground">{n.author ?? "Unknown"} · {formatDateTime(n.created_at)}</div>
                    </li>))}
                </ul>
              ) : <p className="text-muted-foreground">No notes yet.</p>}
              <Can perm={BR.EXCEPTION_MANAGE}>
                <div className="mt-2 flex gap-2">
                  <Textarea aria-label="New note" value={note} onChange={(ev) => setNote(ev.target.value)} maxLength={5000}
                    placeholder="What did you find? Who did you contact?" />
                  <Button disabled={!note.trim()} loading={busy} onClick={async () => {
                    setBusy(true); setError(null);
                    try { await api.post(`${BR_API}/exceptions/${id}/notes`, { body: note.trim() }); setNote(""); await refresh(); }
                    catch (err) { setError(err instanceof ApiError ? err.message : "Could not add the note"); }
                    finally { setBusy(false); }
                  }}>Add note</Button>
                </div>
              </Can>
            </div>
            <ConfirmDialog open={action !== null} onOpenChange={(o) => { if (!o) setAction(null); }} requireReason
              title={action === "reclassify" ? "Change classification" : action === "resolve" ? "Resolve exception" : "Reopen exception"}
              description={action === "reclassify"
                ? `Reclassify as "${meta.data?.classifications.find((c) => c.code === cls)?.label}". The system classification is kept for the record.`
                : action === "resolve" ? "Explain how it was resolved (for example the journal that corrected it). No journal is posted by this action."
                  : "Explain why the exception needs more work."}
              confirmLabel={action === "reclassify" ? "Reclassify" : action === "resolve" ? "Resolve" : "Reopen"}
              onConfirm={async (reason) => {
                const body = action === "reclassify" ? { classification: cls, reason } : { reason };
                await api.post(`${BR_API}/exceptions/${id}/${action}`, body);
                setCls("");
                await refresh();
              }} />
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
