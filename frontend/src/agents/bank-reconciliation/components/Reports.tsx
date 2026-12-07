import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileSpreadsheet, FileText, Landmark } from "lucide-react";
import { useEffect, useState } from "react";
import { ErrorState } from "@/components/common";
import {
  Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Dialog, DialogContent, Field, Input,
  NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { BR, type GeneratedReport, type JournalDefaults, type JournalOptionsInput, type Reconciliation, type ReportKind } from "@/lib/types";
import { formatDate, formatDateTime, formatMoney } from "@/lib/utils";
import { BR_API } from "../api";

const DOCS: { kind: Exclude<ReportKind, "bc_general_journal">; title: string; description: string; icon: typeof FileText }[] = [
  { kind: "reconciliation_workbook", title: "Excel reconciliation workbook", icon: FileSpreadsheet,
    description: "13 sheets: summary, matched, unmatched, schedules, potential matches, adjustments, the statement and the audit log." },
  { kind: "reconciliation_statement_pdf", title: "PDF reconciliation statement", icon: FileText,
    description: "Bank and cashbook sides with every reconciling item, the difference and a sign-off block." },
  { kind: "exception_report_pdf", title: "PDF exception report", icon: FileText,
    description: "Open items grouped by classification, with ages, adjustments and the latest notes." },
];

export function formatBytes(n: number) {
  return n < 1024 ? `${n} B` : n < 1024 * 1024 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function downloadReport(r: GeneratedReport) {
  return api.download(`${BR_API}/reports/${r.id}/download`, r.file_name);
}

/** History table shared by the workspace tab and the Reports page. */
export function ReportHistory({ rows, showPeriod }: { rows: GeneratedReport[]; showPeriod?: boolean }) {
  const [error, setError] = useState<string | null>(null);
  if (!rows.length) return <p className="text-sm text-muted-foreground">No reports generated yet.</p>;
  return (
    <div className="space-y-2">
      {error && <Alert tone="danger">{error}</Alert>}
      <div className="overflow-x-auto">
        <Table>
          <THead><TR><TH>Generated</TH><TH>Report</TH>{showPeriod && <TH>Period</TH>}<TH>File</TH><TH>By</TH><TH>Notes</TH></TR></THead>
          <TBody>
            {rows.map((r) => (
              <TR key={r.id}>
                <TD className="whitespace-nowrap text-sm">{formatDateTime(r.created_at)}</TD>
                <TD className="text-sm">{r.kind_label}
                  {r.summary.status && <div className="text-xs text-muted-foreground">{r.summary.status === "completed" ? "Completed reconciliation" : "Draft"}</div>}</TD>
                {showPeriod && <TD className="whitespace-nowrap text-sm">{formatDate(r.period_start)} – {formatDate(r.period_end)}</TD>}
                <TD className="text-sm">
                  <button type="button" className="inline-flex items-center gap-1 text-left underline"
                    onClick={() => { setError(null); downloadReport(r).catch((e) => setError(e instanceof ApiError ? e.message : "Download failed")); }}>
                    <Download className="h-3.5 w-3.5 shrink-0" />{r.file_name}</button>
                  <div className="text-xs text-muted-foreground" title={`SHA-256 ${r.sha256}`}>{formatBytes(r.size_bytes)} · SHA-256 {r.sha256.slice(0, 12)}…</div>
                </TD>
                <TD className="text-sm">{r.created_by ?? "—"}</TD>
                <TD className="space-y-1 text-xs">
                  {r.out_of_date && <Badge tone="warning">Out of date</Badge>}
                  {r.kind === "bc_general_journal" && <div>{r.summary.lines} line(s), total <span className="num">{formatMoney(r.summary.total ?? "0")}</span></div>}
                  {r.summary.ai_commentary_included && <div>Includes AI commentary</div>}
                  {(r.summary.warnings ?? []).map((w) => <div key={w} className="text-amber-700">{w}</div>)}
                </TD>
              </TR>))}
          </TBody>
        </Table>
      </div>
    </div>);
}

function JournalDialog({ rec, onClose, onDone }: { rec: Reconciliation; onClose: () => void; onDone: (r: GeneratedReport) => void }) {
  const q = useQuery({ queryKey: ["journal-defaults", rec.id],
    queryFn: () => api.get<JournalDefaults>(`${BR_API}/reconciliations/${rec.id}/reports/journal-defaults`) });
  const [v, setV] = useState<JournalOptionsInput | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (q.data && !v) setV(q.data.defaults); }, [q.data, v]);
  const set = <K extends keyof JournalOptionsInput>(k: K, val: JournalOptionsInput[K]) => setV((o) => (o ? { ...o, [k]: val } : o));
  const submit = async () => {
    if (!v) return;
    setBusy(true); setError(null);
    try {
      const r = await api.post<GeneratedReport>(`${BR_API}/reconciliations/${rec.id}/reports`, { kind: "bc_general_journal", journal: v });
      onDone(r);
    } catch (e) { setError(e instanceof ApiError ? e.message : "Could not create the journal file"); }
    finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent title="Business Central general journal"
        description="Journal lines for accepted bank charges, direct debits, direct credits and cashbook corrections. The file is for you to review and bring into Business Central; nothing is posted from here.">
        {q.isLoading || !v ? <Spinner /> : q.isError ? <ErrorState error={q.error} /> : (
          <form noValidate className="space-y-4" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
            {q.data!.from_previous_export && <Alert tone="info">Filled in from the last journal exported for this bank account.</Alert>}
            <p className="text-sm">Up to <b>{q.data!.candidate_lines}</b> line(s) from this reconciliation. Deposits in transit, unpresented payments and bank errors are never journalled.</p>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Business Central bank account No." htmlFor="j-bank" hint="The bank account card No., for example NCBA-OPS">
                <Input id="j-bank" value={v.bc_bank_account_no} maxLength={20} onChange={(e) => set("bc_bank_account_no", e.target.value)} />
              </Field>
              <Field label="Document No. prefix" htmlFor="j-prefix" hint={`Lines are numbered ${v.document_no_prefix || "BREC"}-${rec.period_end.slice(2, 4)}${rec.period_end.slice(5, 7)}-001…`}>
                <Input id="j-prefix" value={v.document_no_prefix} maxLength={8} onChange={(e) => set("document_no_prefix", e.target.value)} />
              </Field>
            </div>
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">Balancing G/L accounts (optional; leave blank to fill in Business Central)</legend>
              <div className="grid gap-3 sm:grid-cols-2">
                {Object.entries(q.data!.categories).map(([k, label]) => (
                  <Field key={k} label={label} htmlFor={`j-off-${k}`}>
                    <Input id={`j-off-${k}`} value={v.offset_accounts[k] ?? ""} maxLength={20}
                      onChange={(e) => set("offset_accounts", { ...v.offset_accounts, [k]: e.target.value })} />
                  </Field>))}
              </div>
            </fieldset>
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Posting date" htmlFor="j-date">
                <NativeSelect id="j-date" value={v.posting_date} onChange={(e) => set("posting_date", e.target.value as JournalOptionsInput["posting_date"])}>
                  <option value="transaction">Transaction date</option><option value="period_end">Period end</option>
                </NativeSelect>
              </Field>
              <Field label="Journal template (optional)" htmlFor="j-tpl"><Input id="j-tpl" value={v.template_name ?? ""} maxLength={10} onChange={(e) => set("template_name", e.target.value)} /></Field>
              <Field label="Journal batch (optional)" htmlFor="j-batch"><Input id="j-batch" value={v.batch_name ?? ""} maxLength={10} onChange={(e) => set("batch_name", e.target.value)} /></Field>
            </div>
            <details className="text-sm">
              <summary className="cursor-pointer font-medium">Columns ({v.columns.length})</summary>
              <div className="mt-2 grid gap-1 sm:grid-cols-2">
                {q.data!.all_columns.map((c) => (
                  <label key={c} className="inline-flex items-center gap-2">
                    <input type="checkbox" checked={v.columns.includes(c)} disabled={c === "Amount" || c === "Account No."}
                      onChange={(e) => set("columns", q.data!.all_columns.filter((x) => (x === c ? e.target.checked : v.columns.includes(x))))} />{c}
                  </label>))}
              </div>
            </details>
            <Field label="File format" htmlFor="j-fmt">
              <NativeSelect id="j-fmt" value={v.file_format} onChange={(e) => set("file_format", e.target.value as JournalOptionsInput["file_format"])}>
                <option value="xlsx">Excel (.xlsx), with a Read me sheet</option><option value="csv">CSV (.csv, UTF-8)</option>
              </NativeSelect>
            </Field>
            {error && <Alert tone="danger">{error}</Alert>}
            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
              <Button type="submit" loading={busy}>Create journal file</Button>
            </div>
          </form>)}
      </DialogContent>
    </Dialog>
  );
}

/** Generate and download reports for one reconciliation. */
export function ReportsPanel({ rec }: { rec: Reconciliation }) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const canGenerate = can(BR.REPORT_GENERATE);
  const hist = useQuery({ queryKey: ["reports", rec.id], queryFn: () => api.get<GeneratedReport[]>(`${BR_API}/reconciliations/${rec.id}/reports`) });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<GeneratedReport | null>(null);
  const [withAi, setWithAi] = useState(true);
  const [journal, setJournal] = useState(false);
  const completed = rec.status === "completed";

  const done = async (r: GeneratedReport) => {
    setNotice(r);
    await qc.invalidateQueries({ queryKey: ["reports"] });
    await downloadReport(r).catch(() => undefined);
  };
  const generate = async (kind: ReportKind) => {
    setBusy(kind); setError(null); setNotice(null);
    try { await done(await api.post<GeneratedReport>(`${BR_API}/reconciliations/${rec.id}/reports`, { kind, include_ai_commentary: withAi })); }
    catch (e) { setError(e instanceof ApiError ? e.message : "Could not generate the report"); }
    finally { setBusy(null); }
  };

  if (!rec.current_run_id) return <Alert tone="info">Run matching first. Reports are built from a matched reconciliation.</Alert>;
  return (
    <div className="space-y-4">
      {!completed && <Alert tone="warning" title="Draft reports">This reconciliation is not marked complete. Reports are labelled DRAFT and may change; the Business Central journal is available once it is complete.</Alert>}
      {error && <Alert tone="danger">{error}</Alert>}
      {notice && (
        <Alert tone="success" title={`${notice.kind_label} created`}>
          {notice.file_name} is downloading. It is also kept below with its checksum.
          {(notice.summary.warnings ?? []).map((w) => <span key={w} className="mt-1 block text-amber-800">{w}</span>)}
        </Alert>)}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {DOCS.map((d) => (
          <Card key={d.kind} className="flex flex-col">
            <CardHeader><CardTitle className="inline-flex items-center gap-2 text-base"><d.icon className="h-4 w-4" />{d.title}</CardTitle>
              <CardDescription>{d.description}</CardDescription></CardHeader>
            <CardContent className="mt-auto">
              {canGenerate && <Button size="sm" variant="outline" loading={busy === d.kind} onClick={() => void generate(d.kind)}>Generate</Button>}
            </CardContent>
          </Card>))}
        <Card className="flex flex-col">
          <CardHeader><CardTitle className="inline-flex items-center gap-2 text-base"><Landmark className="h-4 w-4" />Business Central journal</CardTitle>
            <CardDescription>General journal lines for accepted bank charges, direct debits, direct credits and cashbook corrections. Never posted automatically.</CardDescription></CardHeader>
          <CardContent className="mt-auto space-y-1">
            {canGenerate && <Button size="sm" variant="outline" disabled={!completed} onClick={() => setJournal(true)}>Create journal file…</Button>}
            {!completed && <p className="text-xs text-muted-foreground">Available once the reconciliation is complete.</p>}
          </CardContent>
        </Card>
      </div>
      {canGenerate && (
        <label className="inline-flex items-center gap-2 text-sm">
          <input type="checkbox" checked={withAi} onChange={(e) => setWithAi(e.target.checked)} />
          Include the AI management commentary when it is up to date (clearly labelled as AI-written)
        </label>)}
      <Card>
        <CardHeader><CardTitle className="text-base">Generated for this reconciliation</CardTitle>
          <CardDescription>Every file is kept exactly as generated. "Out of date" means the reconciliation has changed since.</CardDescription></CardHeader>
        <CardContent>{hist.isLoading ? <Spinner /> : hist.isError ? <ErrorState error={hist.error} /> : <ReportHistory rows={hist.data ?? []} />}</CardContent>
      </Card>
      {journal && <JournalDialog rec={rec} onClose={() => setJournal(false)} onDone={async (r) => { setJournal(false); await done(r); }} />}
    </div>
  );
}
