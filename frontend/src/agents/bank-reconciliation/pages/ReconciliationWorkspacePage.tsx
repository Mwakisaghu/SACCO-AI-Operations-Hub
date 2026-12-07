import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, GitCompareArrows, History, Link2, Play, Sparkles } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Can, ConfirmDialog, EmptyState, ErrorState, PageHeader } from "@/components/common";
import {
  Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Dialog, DialogContent, NativeSelect,
  Spinner, Table, TBody, TD, TH, THead, TR,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { BR, PERM, type ReconMatch, type ReconRun, type ReconTxn, type Reconciliation } from "@/lib/types";
import { formatDate, formatDateTime, formatMoney, isZeroMoney, subtractMoney, sumMoney } from "@/lib/utils";
import { BR_API, brPath } from "../api";
import {
  Amount, ClassBadge, ExceptionTable, Kpi, MATCH_TYPE, REVIEW, Tabs, useReconMeta,
} from "../components/recon";
import { ReconciliationAi } from "../components/ReconciliationAi";
import { ReconciliationStatement } from "../components/ReconciliationStatement";
import { ReportsPanel } from "../components/Reports";
import { RECON_STATUS } from "./ReconciliationsPage";

type Tab = "matches" | "unmatched" | "exceptions" | "reconciliation" | "ai" | "reports" | "history";

function TxnLines({ txns }: { txns: ReconTxn[] }) {
  return (
    <div className="space-y-1">
      {txns.map((t) => (
        <div key={t.id} className="text-xs">
          <span className="whitespace-nowrap text-muted-foreground">{formatDate(t.date)}</span>{" "}
          <span className="font-mono">{t.reference ?? "—"}</span>{" "}
          <span className="text-muted-foreground">{t.description}</span>{" "}
          <Amount value={t.amount} />
        </div>))}
    </div>
  );
}

function MatchDetail({ recId, id, onClose }: { recId: string; id: string; onClose: () => void }) {
  const q = useQuery({ queryKey: ["match", id], queryFn: () => api.get<ReconMatch>(`${BR_API}/reconciliations/${recId}/matches/${id}`) });
  const m = q.data;
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent title="Match evidence" description={m ? m.rule_label : ""} className="max-w-3xl">
        {q.isLoading && <Spinner />}
        {m && (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap gap-2">
              <Badge tone={MATCH_TYPE[m.match_type].tone}>{MATCH_TYPE[m.match_type].label}</Badge>
              <Badge tone={REVIEW[m.review_status].tone}>{REVIEW[m.review_status].label}</Badge>
              <Badge tone="neutral">score {m.score}</Badge>
              <Badge tone={isZeroMoney(m.amount_difference) ? "success" : "warning"}>amount difference {formatMoney(m.amount_difference)}</Badge>
              <Badge tone="neutral">{m.date_difference_days} day(s) apart</Badge>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <div><h3 className="mb-1 font-medium">Bank statement ({formatMoney(m.bank_total)})</h3><TxnLines txns={m.bank} /></div>
              <div><h3 className="mb-1 font-medium">Cashbook ({formatMoney(m.book_total)})</h3><TxnLines txns={m.book} /></div>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <div><h3 className="mb-1 font-medium">Reference comparison</h3>
                <pre className="overflow-x-auto rounded bg-muted/50 p-2 text-xs">{JSON.stringify(m.reference_comparison, null, 2)}</pre></div>
              <div><h3 className="mb-1 font-medium">Description comparison</h3>
                <pre className="overflow-x-auto rounded bg-muted/50 p-2 text-xs">{JSON.stringify(m.description_comparison, null, 2)}</pre></div>
            </div>
            <div><h3 className="mb-1 font-medium">Trail</h3>
              <ul className="space-y-1">
                {m.evidence?.map((e, i) => (
                  <li key={i} className="rounded bg-muted/40 p-2 text-xs">
                    <span className="font-medium">{e.kind}</span> · {formatDateTime(e.created_at)}
                    <pre className="mt-1 whitespace-pre-wrap">{JSON.stringify(e.data, null, 2)}</pre>
                  </li>))}
              </ul>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function MatchesTab({ rec, runId, readOnly }: { rec: Reconciliation; runId: string; readOnly: boolean }) {
  const qc = useQueryClient();
  const [type, setType] = useState("");
  const [review, setReview] = useState("");
  const [detail, setDetail] = useState<string | null>(null);
  const [act, setAct] = useState<null | { m: ReconMatch; kind: "confirm" | "reject" | "reverse" }>(null);
  const qs = new URLSearchParams(Object.entries({ match_type: type, review_status: review }).filter(([, v]) => v)).toString();
  const q = useQuery({ queryKey: ["matches", rec.id, runId, qs],
    queryFn: () => api.get<ReconMatch[]>(`${BR_API}/reconciliations/${rec.id}/runs/${runId}/matches?${qs}`) });
  const refresh = () => Promise.all(["matches", "reconciliation", "reconciliations", "exceptions", "unmatched"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <NativeSelect aria-label="Match type" value={type} onChange={(e) => setType(e.target.value)} className="w-44">
          <option value="">All match types</option>
          {Object.entries(MATCH_TYPE).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </NativeSelect>
        <NativeSelect aria-label="Review status" value={review} onChange={(e) => setReview(e.target.value)} className="w-48">
          <option value="">All review states</option>
          {Object.entries(REVIEW).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </NativeSelect>
      </div>
      {q.isLoading ? <Spinner /> : q.error ? <ErrorState error={q.error} /> : !q.data?.length ? (
        <EmptyState icon={Link2} title="No matches for these filters" />
      ) : (
        <div className="overflow-x-auto">
          <Table>
            <THead><TR><TH>Rule</TH><TH>Bank statement</TH><TH>Cashbook</TH><TH className="text-right">Score</TH>
              <TH className="text-right">Days</TH><TH>Status</TH><TH /></TR></THead>
            <TBody>
              {q.data.map((m) => (
                <TR key={m.id}>
                  <TD className="text-xs">
                    <Badge tone={MATCH_TYPE[m.match_type].tone}>{MATCH_TYPE[m.match_type].label}</Badge>
                    <div className="mt-1 text-muted-foreground">{m.rule_label}</div>
                    {!isZeroMoney(m.amount_difference) && <div className="text-warning">difference {formatMoney(m.amount_difference)}</div>}
                  </TD>
                  <TD><TxnLines txns={m.bank} /></TD>
                  <TD><TxnLines txns={m.book} /></TD>
                  <TD className="text-right num">{m.score}</TD>
                  <TD className="text-right num">{m.date_difference_days}</TD>
                  <TD><Badge tone={REVIEW[m.review_status].tone}>{REVIEW[m.review_status].label}</Badge>
                    {m.review_reason && <div className="mt-1 max-w-[12rem] text-xs text-muted-foreground">{m.review_reason}</div>}</TD>
                  <TD className="whitespace-nowrap text-right">
                    <Button size="sm" variant="ghost" onClick={() => setDetail(m.id)}>Evidence</Button>
                    {!readOnly && m.review_status === "pending" && (
                      <Can perm={BR.MATCH_REVIEW}>
                        <Button size="sm" variant="outline" onClick={() => setAct({ m, kind: "confirm" })}>Confirm</Button>{" "}
                        <Button size="sm" variant="outline" onClick={() => setAct({ m, kind: "reject" })}>Reject</Button>
                      </Can>)}
                    {!readOnly && (m.review_status === "auto" || m.review_status === "confirmed") && (
                      <Can perm={BR.MATCH_REVERSE}>
                        <Button size="sm" variant="ghost" className="text-destructive" onClick={() => setAct({ m, kind: "reverse" })}>Reverse</Button>
                      </Can>)}
                  </TD>
                </TR>))}
            </TBody>
          </Table>
        </div>
      )}
      {detail && <MatchDetail recId={rec.id} id={detail} onClose={() => setDetail(null)} />}
      <ConfirmDialog open={act !== null} onOpenChange={(o) => { if (!o) setAct(null); }}
        requireReason={act?.kind !== "confirm"} destructive={act?.kind === "reverse"}
        title={act?.kind === "confirm" ? "Confirm match" : act?.kind === "reject" ? "Reject match" : "Reverse match"}
        description={act?.kind === "confirm" ? "Confirm that these transactions are the same money movement. The decision is kept when matching is run again."
          : act?.kind === "reject" ? "The transactions return to the unmatched lists and this pairing will not be proposed again."
            : "The transactions return to the unmatched lists. The original match stays in the trail."}
        confirmLabel={act?.kind === "confirm" ? "Confirm" : act?.kind === "reject" ? "Reject" : "Reverse"}
        onConfirm={async (reason) => {
          await api.post(`${BR_API}/reconciliations/${rec.id}/matches/${act!.m.id}/${act!.kind}`, act!.kind === "confirm" ? { reason: reason || null } : { reason });
          await refresh();
        }} />
    </div>
  );
}

function UnmatchedTab({ rec, runId, readOnly }: { rec: Reconciliation; runId: string; readOnly: boolean }) {
  const qc = useQueryClient();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["unmatched", rec.id, runId],
    queryFn: () => api.get<{ bank: ReconTxn[]; book: ReconTxn[] }>(`${BR_API}/reconciliations/${rec.id}/runs/${runId}/unmatched`) });
  const [selB, setSelB] = useState<string[]>([]);
  const [selK, setSelK] = useState<string[]>([]);
  const [confirming, setConfirming] = useState(false);
  useEffect(() => { setSelB([]); setSelK([]); }, [runId]);
  const totals = useMemo(() => {
    const b = sumMoney((q.data?.bank ?? []).filter((t) => selB.includes(t.id)).map((t) => t.amount));
    const k = sumMoney((q.data?.book ?? []).filter((t) => selK.includes(t.id)).map((t) => t.amount));
    return { b, k, diff: subtractMoney(b, k) };
  }, [q.data, selB, selK]);
  const selectable = !readOnly && can(BR.MATCH_REVIEW);
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorState error={q.error} />;
  const list = (side: "bank" | "book", rows: ReconTxn[], sel: string[], set: (v: string[]) => void) => (
    <Card>
      <CardHeader><CardTitle>{side === "bank" ? "Bank statement" : "Cashbook"} ({rows.length})</CardTitle></CardHeader>
      <CardContent className="p-0">
        {!rows.length ? <p className="p-4 text-sm text-muted-foreground">Everything is matched.</p> : (
          <Table>
            <TBody>
              {rows.map((t) => (
                <TR key={t.id}>
                  {selectable && <TD className="w-8"><input type="checkbox" aria-label={`Select ${t.reference ?? t.description}`}
                    checked={sel.includes(t.id)} onChange={(e) => set(e.target.checked ? [...sel, t.id] : sel.filter((x) => x !== t.id))} /></TD>}
                  <TD className="whitespace-nowrap text-xs">{formatDate(t.date)}{t.prior_period && <div><Badge tone="warning">prior period</Badge></div>}</TD>
                  <TD className="text-xs"><div className="font-mono">{t.reference ?? "—"}</div><div className="text-muted-foreground">{t.description}</div></TD>
                  <TD className="text-right"><Amount value={t.amount} /></TD>
                  <TD>{t.classification && <ClassBadge code={t.classification} />}</TD>
                </TR>))}
            </TBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
  return (
    <div className="space-y-3">
      {selectable && (
        <div className="sticky top-0 z-10 flex flex-wrap items-center gap-4 rounded-md border border-border bg-card p-3 text-sm">
          <span>Bank selected: <b className="num">{formatMoney(totals.b)}</b></span>
          <span>Cashbook selected: <b className="num">{formatMoney(totals.k)}</b></span>
          <span>Difference: <b className={isZeroMoney(totals.diff) ? "num text-success" : "num text-destructive"}>{formatMoney(totals.diff)}</b></span>
          <Button size="sm" disabled={!selB.length || !selK.length} onClick={() => setConfirming(true)}>Match selected…</Button>
          <span className="text-xs text-muted-foreground">Totals must agree within the amount tolerance ({rec.current_run?.config.amount_tolerance as string}).</span>
        </div>)}
      <div className="grid gap-4 xl:grid-cols-2">
        {list("bank", q.data?.bank ?? [], selB, setSelB)}
        {list("book", q.data?.book ?? [], selK, setSelK)}
      </div>
      <ConfirmDialog open={confirming} onOpenChange={setConfirming} requireReason title="Create a manual match"
        description={`Match ${selB.length} bank and ${selK.length} cashbook transaction(s). The match is recorded as manually confirmed and kept when matching is run again.`}
        confirmLabel="Match" onConfirm={async (reason) => {
          await api.post(`${BR_API}/reconciliations/${rec.id}/matches`, { bank_transaction_ids: selB, cashbook_transaction_ids: selK, reason });
          setSelB([]); setSelK([]);
          await Promise.all(["matches", "reconciliation", "reconciliations", "exceptions", "unmatched"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
        }} />
    </div>
  );
}

function HistoryTab({ rec, viewing, onView }: { rec: Reconciliation; viewing: string; onView: (id: string) => void }) {
  const q = useQuery({ queryKey: ["runs", rec.id], queryFn: () => api.get<ReconRun[]>(`${BR_API}/reconciliations/${rec.id}/runs`) });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorState error={q.error} />;
  return (
    <Table>
      <THead><TR><TH>Run</TH><TH>Status</TH><TH>Finished</TH><TH className="text-right">Exact</TH><TH className="text-right">Suggested</TH>
        <TH className="text-right">Group</TH><TH className="text-right">Carried</TH><TH className="text-right">Unmatched bank / book</TH><TH /></TR></THead>
      <TBody>
        {q.data?.map((r) => {
          const s = (r.stats ?? {}) as Record<string, number>;
          return (
            <TR key={r.id}>
              <TD>Run {r.run_number} {r.is_current && <Badge tone="info">current</Badge>}</TD>
              <TD><Badge tone={r.status === "completed" ? "success" : r.status === "failed" ? "danger" : "warning"}>{r.status}</Badge>
                {r.error && <div className="max-w-xs text-xs text-destructive">{r.error}</div>}</TD>
              <TD className="text-xs">{formatDateTime(r.finished_at)}</TD>
              <TD className="text-right num">{s.exact ?? "—"}</TD><TD className="text-right num">{s.suggested ?? "—"}</TD>
              <TD className="text-right num">{s.group ?? "—"}</TD><TD className="text-right num">{s.carried_matches ?? "—"}</TD>
              <TD className="text-right num">{s.unmatched_bank ?? "—"} / {s.unmatched_book ?? "—"}</TD>
              <TD className="text-right">{r.status === "completed" && (
                <Button size="sm" variant={viewing === r.id ? "default" : "outline"} onClick={() => onView(r.id)}>
                  {viewing === r.id ? "Viewing" : "View"}</Button>)}</TD>
            </TR>);
        })}
      </TBody>
    </Table>
  );
}

export function ReconciliationWorkspacePage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const meta = useReconMeta();
  const { can } = useAuth();
  const [tab, setTab] = useState<Tab>("matches");
  const [viewRun, setViewRun] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const q = useQuery({
    queryKey: ["reconciliation", id],
    queryFn: () => api.get<Reconciliation>(`${BR_API}/reconciliations/${id}`),
    refetchInterval: (query) => (query.state.data?.current_run && ["queued", "running"].includes(query.state.data.current_run.status) ? 1500 : false),
  });
  const runs = useQuery({ queryKey: ["runs", id], queryFn: () => api.get<ReconRun[]>(`${BR_API}/reconciliations/${id}/runs`),
    refetchInterval: (query) => (query.state.data?.some((r) => ["queued", "running"].includes(r.status)) ? 1500 : false) });
  const latest = runs.data?.[0];
  const busy = latest && ["queued", "running"].includes(latest.status);
  useEffect(() => {
    if (latest && !busy) {
      void qc.invalidateQueries({ queryKey: ["reconciliation", id] });
      void qc.invalidateQueries({ queryKey: ["reconciliations"] });
    }
  }, [latest?.status, latest, busy, id, qc]);

  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorState error={q.error} />;
  const rec = q.data!;
  const run = rec.current_run;
  const s = run?.summary;
  const runId = viewRun ?? run?.id ?? null;
  const readOnly = (!!viewRun && viewRun !== run?.id) || !["draft", "in_progress"].includes(rec.status);
  const cur = rec.bank_account.currency;
  const inputs = rec.inputs;

  const start = async () => {
    setError(null); setStarting(true);
    try {
      await api.post(`${BR_API}/reconciliations/${id}/runs`);
      setViewRun(null);
      await Promise.all(["reconciliation", "reconciliations", "runs", "matches", "unmatched", "exceptions"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
    } catch (e) { setError(e instanceof ApiError ? e.message : "Could not start matching"); }
    finally { setStarting(false); }
  };

  return (
    <div className="space-y-6">
      <Link to={brPath("/reconciliations")} className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-4 w-4" />Reconciliations</Link>
      <PageHeader title={`${rec.bank_account.bank_name} · ${rec.bank_account.account_number}`}
        description={`${rec.bank_account.account_name} · ${formatDate(rec.period_start)} – ${formatDate(rec.period_end)} · ${cur}`}
        actions={<div className="flex items-center gap-2">
          <Badge tone={RECON_STATUS[rec.status].tone}>{RECON_STATUS[rec.status].label}</Badge>
          {["draft", "in_progress"].includes(rec.status) && (
            <Can perm={BR.RUN}><Button onClick={start} loading={starting} disabled={!!busy}>
              <Play className="h-4 w-4" />{run ? "Run matching again" : "Run matching"}</Button></Can>)}
        </div>} />
      {error && <Alert tone="danger" title="Matching was not started">{error}</Alert>}
      {busy && latest && <Alert tone="info" title={`Run ${latest.run_number} is ${latest.status}`}>{latest.progress_message ?? "Waiting"} ({latest.progress}%)</Alert>}
      {latest?.status === "failed" && <Alert tone="danger" title={`Run ${latest.run_number} failed`}>{latest.error}</Alert>}

      <Card>
        <CardHeader><CardTitle>Inputs for this period</CardTitle>
          <CardDescription>Transactions dated inside the period from accepted imports, plus items still open on the previous reconciliation.</CardDescription></CardHeader>
        <CardContent className="grid gap-4 text-sm md:grid-cols-3">
          <div><div className="font-medium">Bank statements ({inputs?.bank_transactions ?? 0} transactions)</div>
            {inputs?.statements.length ? inputs.statements.map((st) => (
              <div key={st.id} className="text-xs text-muted-foreground">{formatDate(st.period_start)} – {formatDate(st.period_end)} · opening {formatMoney(st.opening_balance)} · closing {formatMoney(st.closing_balance)}</div>))
              : <div className="text-xs text-destructive">No accepted statement for this period</div>}</div>
          <div><div className="font-medium">Cashbook ({inputs?.cashbook_transactions ?? 0} transactions)</div>
            {inputs?.extracts.length ? inputs.extracts.map((x) => (
              <div key={x.id} className="text-xs text-muted-foreground">{formatDate(x.period_start)} – {formatDate(x.period_end)} · opening {formatMoney(x.opening_balance)} · closing {formatMoney(x.closing_balance)}</div>))
              : <div className="text-xs text-destructive">No accepted cashbook for this period</div>}</div>
          <div><div className="font-medium">Carried forward ({inputs?.prior_period_items ?? 0} items)</div>
            {inputs?.previous_reconciliation_id
              ? <Link className="text-xs text-primary hover:underline" to={brPath(`/reconciliations/${inputs.previous_reconciliation_id}`)}>Previous reconciliation</Link>
              : <div className="text-xs text-muted-foreground">No earlier reconciliation for this account</div>}
            {inputs?.previous_gap_days != null && inputs.previous_gap_days > 1 && (
              <div className="text-xs text-warning">Gap of {inputs.previous_gap_days - 1} day(s) since the previous reconciliation ended.</div>)}</div>
        </CardContent>
      </Card>

      {!run ? (
        <Card><EmptyState icon={GitCompareArrows} title="Matching has not been run">
          Run matching to pair bank and cashbook transactions. Exact matches are confirmed by rule; everything else waits for your review.
        </EmptyState></Card>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
            <Kpi label="Exact" value={s?.active_by_type.exact ?? 0} tone="success" />
            <Kpi label="Awaiting review" value={s?.pending_review ?? 0} tone={s?.pending_review ? "warning" : undefined} hint="Suggested and group matches" />
            <Kpi label="Group / manual" value={(s?.active_by_type.group ?? 0) + (s?.active_by_type.manual ?? 0)} />
            <Kpi label="Unmatched bank" value={s?.open_exceptions.bank ?? 0} />
            <Kpi label="Unmatched cashbook" value={s?.open_exceptions.book ?? 0} />
            <Kpi label="Open value" value={formatMoney(s?.open_exception_value ?? "0.00")} hint={`${cur}, absolute`} />
          </div>
          {s && Object.keys(s.open_by_classification).length > 0 && (
            <div className="flex flex-wrap gap-2 text-sm">
              {Object.entries(s.open_by_classification).map(([code, n]) => (
                <span key={code} className="inline-flex items-center gap-1"><ClassBadge code={code} /> <span className="num">{n}</span></span>))}
            </div>)}
          {s && s.pending_review === 0 && s.open_exceptions.bank + s.open_exceptions.book === 0 && (
            <Alert tone="success" title="Everything is matched">No open exceptions remain for this run.</Alert>)}
          {viewRun && viewRun !== run.id && (
            <Alert tone="info" title="Viewing an earlier run">This run is kept as history and cannot be changed.{" "}
              <button className="underline" onClick={() => setViewRun(null)}>Back to the current run</button></Alert>)}
          <Tabs<Tab> value={tab} onChange={setTab} tabs={[
            { value: "matches", label: "Matches" }, { value: "unmatched", label: "Unmatched" },
            { value: "exceptions", label: "Exceptions" }, { value: "reconciliation", label: "Reconciliation" },
            ...(can(PERM.AI_USE) ? [{ value: "ai" as const, label: <span className="inline-flex items-center gap-1"><Sparkles className="h-3.5 w-3.5" />AI assistance</span> }] : []),
            ...(can(BR.REPORT_VIEW) ? [{ value: "reports" as const, label: "Reports" }] : []),
            { value: "history", label: <span className="inline-flex items-center gap-1"><History className="h-3.5 w-3.5" />Run history</span> }]} />
          {runId && tab === "matches" && <MatchesTab rec={rec} runId={runId} readOnly={readOnly} />}
          {runId && tab === "unmatched" && <UnmatchedTab rec={rec} runId={runId} readOnly={readOnly} />}
          {tab === "exceptions" && (
            <ExceptionTable params={{ reconciliation_id: rec.id, ...(viewRun && viewRun !== run.id ? { include_history: "true" } : {}) }}
              emptyText="No open exceptions" />)}
          {tab === "reconciliation" && <ReconciliationStatement rec={rec} />}
          {tab === "ai" && <ReconciliationAi rec={rec} />}
          {tab === "reports" && <ReportsPanel rec={rec} />}
          {tab === "history" && <HistoryTab rec={rec} viewing={runId ?? ""} onView={(rid) => { setViewRun(rid === run.id ? null : rid); setTab("matches"); }} />}
          {meta.isError && <Alert tone="warning">Could not load classification labels.</Alert>}
        </>
      )}
    </div>
  );
}
