import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, FileUp, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { Can, ConfirmDialog, ErrorState, PageHeader } from "@/components/common";
import { Alert, Button, Card, CardContent, CardHeader, CardTitle, Dialog, DialogContent, Field, Input, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import { FA_API } from "../api";
import { FA, type DataCatalogue, type Upload } from "../types";

export function DataPage() {
  const qc = useQueryClient();
  const data = useQuery({ queryKey: ["fa-data"], queryFn: () => api.get<DataCatalogue>(`${FA_API}/data`) });
  const uploads = useQuery({ queryKey: ["fa-uploads"], queryFn: () => api.get<Upload[]>(`${FA_API}/uploads`) });
  const [preview, setPreview] = useState<Upload | null>(null);
  const [removing, setRemoving] = useState<Upload | null>(null);
  const [desc, setDesc] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["fa-uploads"] }); qc.invalidateQueries({ queryKey: ["fa-data"] }); qc.invalidateQueries({ queryKey: ["fa-overview"] }); };

  async function upload() {
    const f = file.current?.files?.[0];
    if (!f) return;
    setBusy(true); setError(null);
    const form = new FormData(); form.append("file", f); if (desc.trim()) form.append("description", desc.trim());
    try { await api.upload(`${FA_API}/uploads`, form); setDesc(""); if (file.current) file.current.value = ""; refresh(); }
    catch (e) { setError(e instanceof ApiError ? e.message : "Upload failed"); }
    setBusy(false);
  }
  async function open(u: Upload) {
    try { setPreview(await api.get<Upload>(`${FA_API}/uploads/${u.id}`)); } catch (e) { setError(e instanceof ApiError ? e.message : "Could not open the file"); }
  }

  if (data.isLoading) return <Spinner />;
  if (data.isError) return <ErrorState error={data.error} />;
  const d = data.data!;
  return (
    <div className="space-y-5">
      <PageHeader title="Data" description="The analyst reads accepted imports from Financial Reporting (read-only) and files you upload here. It never changes them." />
      <Card>
        <CardHeader><CardTitle className="text-sm">Imported accounting data</CardTitle></CardHeader>
        <CardContent className="p-0">
          {!d.actuals.length && !d.budgets.length ? <p className="px-5 pb-5 text-sm text-muted-foreground">Nothing imported yet. Import a chart of accounts and trial balances in Financial Reporting › Data Imports.</p> : (
            <div className="overflow-x-auto"><Table>
              <THead><TR><TH>Dataset</TH><TH>Kind</TH><TH>Period</TH><TH className="text-right">Months</TH><TH className="text-right">Accounts</TH><TH>Imported</TH></TR></THead>
              <TBody>{[...d.actuals.map((x) => ({ ...x, kind: "Actual" })), ...d.budgets.map((x) => ({ ...x, kind: "Budget" }))].map((x) => (
                <TR key={x.id}><TD className="font-medium">{x.label}</TD><TD>{x.kind}</TD><TD className="text-sm">{x.period_start} to {x.period_end}</TD>
                  <TD className="num text-right">{x.months}</TD><TD className="num text-right">{x.accounts}</TD><TD className="text-sm">{formatDateTime(x.created_at)}</TD></TR>))}</TBody>
            </Table></div>)}
          <div className="grid gap-4 border-t border-border px-5 py-4 text-sm sm:grid-cols-3">
            <p><span className="text-muted-foreground">Chart of accounts</span><br />{d.chart_of_accounts} accounts</p>
            <p><span className="text-muted-foreground">Loan portfolios</span><br />{d.loan_portfolios.map((p) => p.label).join(", ") || "None"}</p>
            <p><span className="text-muted-foreground">Fixed asset registers</span><br />{d.asset_registers.map((p) => p.label).join(", ") || "None"}</p>
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle className="text-sm">Uploaded files</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          <Can perm={FA.UPLOAD}>
            <div className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]">
              <Field label="File (.xlsx, .xls, .csv, .txt)" htmlFor="fa-file"><Input id="fa-file" ref={file} type="file" accept=".xlsx,.xls,.csv,.txt" /></Field>
              <Field label="Description (optional)" htmlFor="fa-desc"><Input id="fa-desc" value={desc} maxLength={300} onChange={(e) => setDesc(e.target.value)} placeholder="e.g. 2027 deposit growth plan" /></Field>
              <Button onClick={upload} disabled={busy}><FileUp className="size-4" />{busy ? "Uploading…" : "Upload"}</Button>
            </div>
            <p className="text-xs text-muted-foreground">Supporting data such as management accounts, plans or schedules. Macro-enabled workbooks are refused; formulas are never run. Do not upload member personal data.</p>
          </Can>
          {error && <Alert tone="danger">{error}</Alert>}
          {uploads.isLoading ? <Spinner /> : !uploads.data?.length ? <p className="text-sm text-muted-foreground">No files uploaded.</p> : (
            <div className="overflow-x-auto"><Table>
              <THead><TR><TH>File</TH><TH>Description</TH><TH className="text-right">Rows</TH><TH>Uploaded</TH><TH><span className="sr-only">Actions</span></TH></TR></THead>
              <TBody>{uploads.data.map((u) => (
                <TR key={u.id}><TD className="font-medium">{u.file_name}{u.truncated && <span className="ml-1 text-xs text-warning">(first 5,000 rows)</span>}</TD><TD className="text-sm">{u.description}</TD>
                  <TD className="num text-right">{u.rows}</TD><TD className="text-sm">{formatDateTime(u.created_at)}</TD>
                  <TD className="whitespace-nowrap text-right"><Button size="sm" variant="ghost" onClick={() => open(u)}><Eye className="size-4" />Preview</Button>
                    <Can perm={FA.UPLOAD}><Button size="sm" variant="ghost" onClick={() => setRemoving(u)} aria-label={`Remove ${u.file_name}`}><Trash2 className="size-4" /></Button></Can></TD></TR>))}</TBody>
            </Table></div>)}
        </CardContent>
      </Card>
      {preview && (
        <Dialog open onOpenChange={(v) => !v && setPreview(null)}>
          <DialogContent title={preview.file_name} description={`${preview.rows} rows · ${preview.columns} columns${preview.sheet ? ` · sheet ${preview.sheet}` : ""} · first 50 rows shown`} className="max-w-4xl">
            <div className="max-h-[60vh] overflow-auto rounded-md border border-border"><Table>
              <THead><TR>{preview.headers?.map((h, i) => <TH key={i}>{h}</TH>)}</TR></THead>
              <TBody>{preview.preview?.map((r, i) => <TR key={i}>{r.map((c, j) => <TD key={j} className="py-1.5 text-xs">{c}</TD>)}</TR>)}</TBody>
            </Table></div>
          </DialogContent>
        </Dialog>)}
      <ConfirmDialog open={!!removing} onOpenChange={(v) => !v && setRemoving(null)} title="Remove this file?" destructive confirmLabel="Remove"
        description="It will not be offered for new analyses. Earlier analyses keep the figures they used."
        onConfirm={async () => { await api.delete(`${FA_API}/uploads/${removing!.id}`); setRemoving(null); refresh(); }} />
    </div>);
}
