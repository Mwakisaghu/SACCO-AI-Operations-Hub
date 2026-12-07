import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ChevronDown, ChevronRight, Lock, Plus } from "lucide-react";
import { Fragment, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Can, ConfirmDialog, ErrorState } from "@/components/common";
import {
  Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Dialog, DialogContent, Field, Input,
  NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR, Textarea,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import {
  BR, type ComponentCode, type CompletionEvent, type ReconAdjustment, type ReconCalculation, type ReconTxn, type Reconciliation,
} from "@/lib/types";
import { cn, formatDate, formatDateTime, formatMoney } from "@/lib/utils";
import { BR_API } from "../api";
import { DocumentsPanel } from "./Documents";
import { Amount } from "./recon";

const STATUS_TONE = { proposed: "warning", accepted: "success", rejected: "neutral", void: "neutral" } as const;
const STATUS_LABEL = { proposed: "Proposed", accepted: "Accepted", rejected: "Rejected", void: "Withdrawn / no longer applies" } as const;
const POSITIVE: ComponentCode[] = ["deposits_in_transit", "unrecorded_bank_credits"];
const NEGATIVE: ComponentCode[] = ["unpresented_payments", "unrecorded_bank_debits"];
export const COMPONENT_OPTIONS: { code: ComponentCode; label: string; hint: string }[] = [
  { code: "bank_errors", label: "Bank error", hint: "+ if the bank owes the SACCO money, − if the bank over-credited" },
  { code: "cashbook_corrections", label: "Cashbook correction", hint: "+ raises the cashbook balance, − lowers it" },
  { code: "deposits_in_transit", label: "Deposit in transit", hint: "Positive amount" },
  { code: "unpresented_payments", label: "Unpresented payment", hint: "Negative amount (money out)" },
  { code: "unrecorded_bank_credits", label: "Bank credit not in cashbook", hint: "Positive amount" },
  { code: "unrecorded_bank_debits", label: "Bank debit not in cashbook", hint: "Negative amount (money out)" },
];

function useRefresh(recId: string) {
  const qc = useQueryClient();
  return () => Promise.all(["calculation", "adjustments", "reconciliation", "reconciliations", "completions", "exceptions", "unmatched"]
    .map((k) => qc.invalidateQueries({ queryKey: [k] }))).then(() => qc.invalidateQueries({ queryKey: ["documents", recId] }));
}

function Row({ label, value, strong, muted, indent }: { label: string; value: string | null | undefined; strong?: boolean; muted?: boolean; indent?: boolean }) {
  return (
    <div className={cn("flex items-baseline justify-between gap-4 py-1", strong && "border-t border-border pt-2 font-semibold", muted && "text-muted-foreground", indent && "pl-4")}>
      <span>{label}</span>
      <span className="num">{value == null ? "—" : formatMoney(value)}</span>
    </div>
  );
}

function SideCard({ title, opening, closingLabel, closing, comps, adjustedLabel, adjusted }: {
  title: string; opening: string | null | undefined; closingLabel: string; closing: string | null | undefined;
  comps: NonNullable<ReconCalculation["components"]>; adjustedLabel: string; adjusted: string | null | undefined;
}) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Card>
      <CardHeader><CardTitle>{title}</CardTitle></CardHeader>
      <CardContent className="text-sm">
        <Row label="Opening balance" value={opening} muted />
        <Row label={closingLabel} value={closing} />
        {comps.map((c) => {
          const isOpen = open === c.code;
          const display = NEGATIVE.includes(c.code) && c.total.startsWith("-") ? c.total.slice(1) : c.total;
          return (
            <Fragment key={c.code}>
              <button type="button" className="flex w-full items-baseline justify-between gap-4 py-1 pl-4 text-left hover:bg-muted/40"
                onClick={() => setOpen(isOpen ? null : c.code)} aria-expanded={isOpen} disabled={!c.count}>
                <span className="inline-flex items-center gap-1">
                  {c.count ? (isOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />) : <span className="w-3.5" />}
                  {c.label} <span className="text-xs text-muted-foreground">({c.count})</span>
                </span>
                <span className="num">{NEGATIVE.includes(c.code) ? `(${formatMoney(display)})` : formatMoney(c.total)}</span>
              </button>
              {isOpen && (
                <ul className="mb-1 ml-9 space-y-0.5 text-xs">
                  {c.lines.map((l) => (
                    <li key={l.id} className="flex justify-between gap-2">
                      <span>{l.description} {l.status === "proposed" && <Badge tone="warning">proposed</Badge>}
                        {l.source === "manual" && <Badge tone="info">manual</Badge>}</span>
                      <Amount value={l.amount} />
                    </li>))}
                </ul>
              )}
            </Fragment>
          );
        })}
        <Row label={adjustedLabel} value={adjusted} strong />
      </CardContent>
    </Card>
  );
}

const manualSchema = z.object({
  component: z.enum(["deposits_in_transit", "unpresented_payments", "bank_errors", "unrecorded_bank_credits", "unrecorded_bank_debits", "cashbook_corrections"]),
  amount: z.string().regex(/^-?\d{1,3}(,?\d{3})*(\.\d{1,2})?$/, "Enter an amount such as -1,250.00"),
  description: z.string().min(3, "Describe the adjustment"),
  link: z.string(),
}).superRefine((v, ctx) => {
  const n = Number(v.amount.replace(/,/g, ""));
  if (n === 0) ctx.addIssue({ code: "custom", path: ["amount"], message: "The amount cannot be zero" });
  if (POSITIVE.includes(v.component) && n < 0) ctx.addIssue({ code: "custom", path: ["amount"], message: "Must be positive" });
  if (NEGATIVE.includes(v.component) && n > 0) ctx.addIssue({ code: "custom", path: ["amount"], message: "Must be negative (money out)" });
});
type ManualValues = z.infer<typeof manualSchema>;

function ManualAdjustmentDialog({ rec, onClose }: { rec: Reconciliation; onClose: () => void }) {
  const refresh = useRefresh(rec.id);
  const [error, setError] = useState<string | null>(null);
  const un = useQuery({ queryKey: ["unmatched", rec.id, "current"],
    queryFn: () => api.get<{ bank: ReconTxn[]; book: ReconTxn[] }>(`${BR_API}/reconciliations/${rec.id}/runs/current/unmatched`) });
  const { register, handleSubmit, watch, formState: { errors, isSubmitting } } = useForm<ManualValues>({
    resolver: zodResolver(manualSchema), defaultValues: { component: "bank_errors", amount: "", description: "", link: "" } });
  const comp = watch("component");
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent title="Record an adjustment" className="max-w-xl"
        description="Use this for items the system cannot propose, such as bank errors and cashbook corrections. Link the transaction it relates to, or attach a supporting document afterwards: an adjustment without evidence blocks completion. No journal is posted.">
        <form noValidate className="space-y-4" onSubmit={handleSubmit(async (v) => {
          setError(null);
          const [side, id] = v.link ? v.link.split(":") : [null, null];
          try {
            await api.post(`${BR_API}/reconciliations/${rec.id}/adjustments`, {
              component: v.component, amount: v.amount.replace(/,/g, ""), description: v.description,
              transaction_side: side, transaction_id: id });
            await refresh(); onClose();
          } catch (e) { setError(e instanceof ApiError ? e.message : "Could not record the adjustment"); }
        })}>
          {error && <Alert tone="danger">{error}</Alert>}
          <Field label="Type" htmlFor="adj-comp" hint={COMPONENT_OPTIONS.find((o) => o.code === comp)?.hint}>
            <NativeSelect id="adj-comp" {...register("component")}>
              {COMPONENT_OPTIONS.map((o) => <option key={o.code} value={o.code}>{o.label}</option>)}
            </NativeSelect>
          </Field>
          <Field label={`Amount (${rec.bank_account.currency})`} htmlFor="adj-amount" error={errors.amount?.message}>
            <Input id="adj-amount" className="num" placeholder="-1,250.00" {...register("amount")} />
          </Field>
          <Field label="Description" htmlFor="adj-desc" error={errors.description?.message}>
            <Textarea id="adj-desc" placeholder="What is wrong and how it will be corrected" {...register("description")} />
          </Field>
          <Field label="Related transaction (optional, counts as evidence)" htmlFor="adj-link">
            <NativeSelect id="adj-link" {...register("link")}>
              <option value="">None (attach a document after saving)</option>
              {(["bank", "book"] as const).map((side) => (
                <optgroup key={side} label={side === "bank" ? "Unmatched bank statement lines" : "Unmatched cashbook entries"}>
                  {un.data?.[side].map((t) => (
                    <option key={t.id} value={`${side}:${t.id}`}>{formatDate(t.date)} · {t.reference ?? t.description} · {formatMoney(t.amount)}</option>))}
                </optgroup>))}
            </NativeSelect>
          </Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" loading={isSubmitting}>Record adjustment</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function AdjustmentsTable({ rec, editable }: { rec: Reconciliation; editable: boolean }) {
  const refresh = useRefresh(rec.id);
  const [show, setShow] = useState<"active" | "all">("active");
  const [act, setAct] = useState<null | { a: ReconAdjustment; kind: "reject" | "restore" | "withdraw" }>(null);
  const [docsFor, setDocsFor] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["adjustments", rec.id, show],
    queryFn: () => api.get<ReconAdjustment[]>(`${BR_API}/reconciliations/${rec.id}/adjustments${show === "active" ? "?status=proposed,accepted" : ""}`) });
  const proposed = q.data?.filter((a) => a.status === "proposed") ?? [];
  const run = async (fn: () => Promise<unknown>) => {
    setError(null);
    try { await fn(); await refresh(); } catch (e) { setError(e instanceof ApiError ? e.message : "Action failed"); }
  };
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div><CardTitle>Adjustments</CardTitle>
            <CardDescription>Proposed by the system from classified exceptions, or recorded by a person. Each one is linked to its transaction or a supporting document.</CardDescription></div>
          <div className="flex flex-wrap gap-2">
            <NativeSelect aria-label="Show adjustments" value={show} onChange={(e) => setShow(e.target.value as "active" | "all")} className="w-60">
              <option value="active">Proposed and accepted</option><option value="all">All, including rejected</option>
            </NativeSelect>
            {editable && <Can perm={BR.ADJUST}>
              {proposed.length > 0 && <Button size="sm" onClick={() => void run(() => api.post(`${BR_API}/reconciliations/${rec.id}/adjustments/accept`, { all_proposed: true }))}>
                <CheckCircle2 className="h-4 w-4" />Accept all proposed ({proposed.length})</Button>}
              <Button size="sm" variant="outline" onClick={() => setAdding(true)}><Plus className="h-4 w-4" />Record adjustment</Button>
            </Can>}
          </div>
        </div>
      </CardHeader>
      <CardContent className="p-0">
        {error && <Alert tone="danger" className="m-4">{error}</Alert>}
        {q.isLoading ? <Spinner /> : q.error ? <ErrorState error={q.error} /> : !q.data?.length ? (
          <p className="p-4 text-sm text-muted-foreground">No adjustments.</p>
        ) : (
          <Table>
            <THead><TR><TH>Type</TH><TH>Description</TH><TH className="text-right">Amount</TH><TH>Status</TH><TH>Evidence</TH><TH /></TR></THead>
            <TBody>
              {q.data.map((a) => (
                <Fragment key={a.id}>
                  <TR>
                    <TD className="text-xs">{a.component_label}<div className="text-muted-foreground">{a.source === "system" ? `System · ${a.rule}` : `Manual · ${a.created_by ?? ""}`}</div></TD>
                    <TD className="max-w-[24rem] text-xs">{a.description}{a.decision_reason && <div className="text-muted-foreground">Reason: {a.decision_reason}</div>}</TD>
                    <TD className="text-right"><Amount value={a.amount} /></TD>
                    <TD><Badge tone={STATUS_TONE[a.status]}>{STATUS_LABEL[a.status]}</Badge></TD>
                    <TD className="text-xs">{a.transaction_id ? "Linked transaction" : null}
                      {a.documents > 0 && <div>{a.documents} document(s)</div>}
                      {!a.has_evidence && <Badge tone="danger">Evidence needed</Badge>}</TD>
                    <TD className="whitespace-nowrap text-right">
                      {a.source === "manual" && <Button size="sm" variant="ghost" onClick={() => setDocsFor(docsFor === a.id ? null : a.id)}>Documents</Button>}
                      {editable && <Can perm={BR.ADJUST}>
                        {a.status === "proposed" && <Button size="sm" variant="outline"
                          onClick={() => void run(() => api.post(`${BR_API}/reconciliations/${rec.id}/adjustments/accept`, { ids: [a.id] }))}>Accept</Button>}{" "}
                        {a.source === "system" && (a.status === "proposed" || a.status === "accepted") && <Button size="sm" variant="ghost" onClick={() => setAct({ a, kind: "reject" })}>Reject</Button>}
                        {a.source === "system" && a.status === "rejected" && <Button size="sm" variant="ghost" onClick={() => setAct({ a, kind: "restore" })}>Restore</Button>}
                        {a.source === "manual" && a.status === "accepted" && <Button size="sm" variant="ghost" className="text-destructive" onClick={() => setAct({ a, kind: "withdraw" })}>Withdraw</Button>}
                      </Can>}
                    </TD>
                  </TR>
                  {docsFor === a.id && <TR><TD colSpan={6}><DocumentsPanel recId={rec.id} adjustmentId={a.id} editable={editable && a.status === "accepted"} /></TD></TR>}
                </Fragment>))}
            </TBody>
          </Table>
        )}
      </CardContent>
      {adding && <ManualAdjustmentDialog rec={rec} onClose={() => setAdding(false)} />}
      <ConfirmDialog open={act !== null} onOpenChange={(o) => { if (!o) setAct(null); }} requireReason destructive={act?.kind !== "restore"}
        title={act?.kind === "reject" ? "Reject adjustment" : act?.kind === "restore" ? "Restore adjustment" : "Withdraw adjustment"}
        description={act?.kind === "reject" ? "The item stays unexplained and the reconciliation will not balance until it is explained another way. The decision is kept when matching is run again."
          : act?.kind === "restore" ? "The adjustment returns as proposed." : "The adjustment no longer counts. It stays in the history."}
        confirmLabel={act?.kind === "reject" ? "Reject" : act?.kind === "restore" ? "Restore" : "Withdraw"}
        onConfirm={async (reason) => { await api.post(`${BR_API}/reconciliations/${rec.id}/adjustments/${act!.a.id}/${act!.kind}`, { reason }); await refresh(); }} />
    </Card>
  );
}

export function ReconciliationStatement({ rec }: { rec: Reconciliation }) {
  const refresh = useRefresh(rec.id);
  const q = useQuery({ queryKey: ["calculation", rec.id], queryFn: () => api.get<ReconCalculation>(`${BR_API}/reconciliations/${rec.id}/calculation`) });
  const hist = useQuery({ queryKey: ["completions", rec.id], queryFn: () => api.get<CompletionEvent[]>(`${BR_API}/reconciliations/${rec.id}/completions`) });
  const [completing, setCompleting] = useState(false);
  const [reopening, setReopening] = useState(false);
  const [note, setNote] = useState("");
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorState error={q.error} />;
  const c = q.data!;
  if (!c.available) return <Alert tone="info">Run matching to see the reconciliation statement.</Alert>;
  const editable = c.status !== "completed";
  const comps = c.components ?? [];
  const cur = c.currency;
  return (
    <div className="space-y-4">
      {c.status === "completed" ? (
        <Alert tone="success" title={`Completed by ${c.completed_by ?? "unknown"} on ${formatDateTime(c.completed_at)}`}>
          <div className="flex flex-wrap items-center gap-3"><span className="inline-flex items-center gap-1"><Lock className="h-4 w-4" />Locked: reopen it, with a reason, to make changes.</span>
            <Can perm={BR.COMPLETE}><Button size="sm" variant="outline" onClick={() => setReopening(true)}>Reopen…</Button></Can></div>
        </Alert>
      ) : c.blockers.length > 0 ? (
        <Alert tone="warning" title="Before this reconciliation can be completed">
          <ul className="ml-4 list-disc">{c.blockers.map((b) => <li key={b}>{b}</li>)}</ul>
        </Alert>
      ) : (
        <Alert tone="success" title="Ready to complete">The adjusted balances agree and nothing is waiting for review.</Alert>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <SideCard title={`Bank (${cur})`} opening={c.statement_opening} closingLabel="Statement closing balance at period end"
          closing={c.statement_closing} comps={comps.filter((x) => x.side === "bank")} adjustedLabel="Adjusted bank balance" adjusted={c.adjusted_bank} />
        <SideCard title={`Cashbook (${cur})`} opening={c.cashbook_opening} closingLabel="Cashbook closing balance at period end"
          closing={c.cashbook_closing} comps={comps.filter((x) => x.side === "cashbook")} adjustedLabel="Adjusted cashbook balance" adjusted={c.adjusted_cashbook} />
      </div>

      <Card>
        <CardContent className="flex flex-wrap items-center justify-between gap-4 py-4">
          <div>
            <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Remaining difference (adjusted bank − adjusted cashbook)</div>
            <div className={cn("text-2xl font-semibold num", c.balanced ? "text-success" : "text-destructive")}>{c.difference == null ? "—" : formatMoney(c.difference, cur)}</div>
            <div className="text-xs text-muted-foreground">Allowed: {formatMoney(c.precision ?? "0.00")} · Run {c.run_number}</div>
          </div>
          <Badge tone={c.balanced ? "success" : "danger"}>{c.balanced ? "Balanced" : "Not balanced"}</Badge>
          {editable && <Can perm={BR.COMPLETE}>
            <Button disabled={!c.can_complete} onClick={() => setCompleting(true)}><CheckCircle2 className="h-4 w-4" />Mark complete…</Button>
          </Can>}
        </CardContent>
      </Card>

      {(c.notes?.length || c.problems?.length) ? (
        <div className="space-y-2">
          {c.notes?.map((n) => <Alert key={n} tone="info">{n}</Alert>)}
          {c.problems?.map((p) => <Alert key={p} tone="danger">{p}</Alert>)}
        </div>) : null}

      {c.unexplained_items && c.unexplained_items.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Items with no adjustment ({c.unexplained_items.length})</CardTitle>
            <CardDescription>These open items are not covered by any adjustment, so they make up the remaining difference. Reclassify them in Exceptions, or record an adjustment with evidence.</CardDescription></CardHeader>
          <CardContent className="p-0">
            <Table><THead><TR><TH>Date</TH><TH>Side</TH><TH>Reference</TH><TH>Description</TH><TH>Classification</TH><TH className="text-right">Amount</TH></TR></THead>
              <TBody>{c.unexplained_items.map((u) => (
                <TR key={u.exception_id}><TD>{formatDate(u.date)}</TD><TD className="text-xs">{u.side === "bank" ? "Bank statement" : "Cashbook"}</TD>
                  <TD className="font-mono text-xs">{u.reference ?? "—"}</TD><TD className="text-xs">{u.description}</TD>
                  <TD className="text-xs">{u.classification_label}</TD><TD className="text-right"><Amount value={u.amount} /></TD></TR>))}
              </TBody></Table>
          </CardContent>
        </Card>
      )}

      <AdjustmentsTable rec={rec} editable={editable} />

      {hist.data && hist.data.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Completion history</CardTitle></CardHeader>
          <CardContent className="p-0">
            <Table><THead><TR><TH>When</TH><TH>Action</TH><TH>By</TH><TH className="text-right">Adjusted bank</TH><TH className="text-right">Difference</TH><TH>Reason / note</TH></TR></THead>
              <TBody>{hist.data.map((h) => (
                <TR key={h.id}><TD className="text-xs">{formatDateTime(h.at)}</TD>
                  <TD><Badge tone={h.action === "completed" ? "success" : "warning"}>{h.action === "completed" ? "Completed" : "Reopened"}</Badge></TD>
                  <TD className="text-xs">{h.actor}</TD><TD className="text-right num">{formatMoney(h.adjusted_bank)}</TD>
                  <TD className="text-right num">{formatMoney(h.difference)}</TD><TD className="text-xs">{h.reason}</TD></TR>))}
              </TBody></Table>
          </CardContent>
        </Card>
      )}

      <Dialog open={completing} onOpenChange={setCompleting}>
        <DialogContent title="Mark reconciliation complete"
          description="The reconciliation is locked once complete: no runs, reviews, adjustments or documents until someone reopens it with a reason. The calculation is saved exactly as shown.">
          <div className="space-y-4">
            <div className="rounded-md bg-muted/50 p-3 text-sm">
              <Row label="Adjusted bank balance" value={c.adjusted_bank} /><Row label="Adjusted cashbook balance" value={c.adjusted_cashbook} />
              <Row label="Difference" value={c.difference} strong />
            </div>
            <Field label="Note (optional)" htmlFor="complete-note"><Textarea id="complete-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} /></Field>
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setCompleting(false)}>Cancel</Button>
              <Button onClick={async () => { await api.post(`${BR_API}/reconciliations/${rec.id}/complete`, { note: note || null }); setNote(""); setCompleting(false); await refresh(); }}>
                Mark complete</Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
      <ConfirmDialog open={reopening} onOpenChange={setReopening} requireReason title="Reopen reconciliation"
        description="Explain why it needs to change. The completed calculation stays in the history." confirmLabel="Reopen"
        onConfirm={async (reason) => { await api.post(`${BR_API}/reconciliations/${rec.id}/reopen`, { reason }); await refresh(); }} />
    </div>
  );
}
