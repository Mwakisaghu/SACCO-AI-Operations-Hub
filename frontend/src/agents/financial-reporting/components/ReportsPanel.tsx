import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileSpreadsheet, FileText } from "lucide-react";
import { useState } from "react";
import { Can, ErrorState } from "@/components/common";
import { Alert, Badge, Button, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import { FR_API } from "../api";
import { FR, type FrReport } from "../types";

const KINDS: [string, string, string][] = [
  ["workbook", "Excel reporting pack", "Every statement, schedule, variance, validation and commentary sheet, with source references"],
  ["statements_pdf", "PDF financial statements", "The four statements, commentary and validation status"],
  ["pack_pdf", "PDF consolidated pack", "Statements, schedules, trial balance, variance and validation in one file"],
  ["trial_balance_pdf", "PDF trial balance", ""],
  ["schedules_pdf", "PDF supporting schedules", ""],
  ["variance_pdf", "PDF variance analysis", "With indicators and segment results"],
  ["validation_pdf", "PDF validation report", ""],
  ["commentary_pdf", "PDF management commentary", ""],
];

export function ReportList({ items }: { items: FrReport[] }) {
  if (!items.length) return <p className="text-sm text-muted-foreground">No reports generated yet.</p>;
  return (
    <Table>
      <THead><tr><TH>File</TH><TH>Generated</TH><TH>SHA-256</TH><TH /></tr></THead>
      <TBody>{items.map((r) => (
        <TR key={r.id}>
          <TD><div className="font-medium">{r.file_name}</div><div className="text-xs text-muted-foreground">{r.kind_label}</div>
            {r.out_of_date && <Badge tone="warning">Commentary or reviews changed since</Badge>}</TD>
          <TD className="text-xs">{formatDateTime(r.created_at)}<br />{r.created_by}</TD>
          <TD className="font-mono text-[11px] text-muted-foreground">{r.sha256.slice(0, 16)}…</TD>
          <TD><Button size="sm" variant="outline" onClick={() => api.download(`${FR_API}/reports/${r.id}/download`, r.file_name)}><Download />Download</Button></TD>
        </TR>))}</TBody>
    </Table>
  );
}

export function ReportsPanel({ runId, preliminary }: { runId: string; preliminary: boolean }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["fr-reports", runId], queryFn: () => api.get<FrReport[]>(`${FR_API}/runs/${runId}/reports`) });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="space-y-4">
      {preliminary && <Alert tone="warning" title="Preliminary">This run has high-severity validation exceptions. Reports are marked PRELIMINARY on every page.</Alert>}
      <Can perm={FR.REPORT_GENERATE}>
        <div className="grid gap-2 md:grid-cols-2">
          {KINDS.map(([k, label, desc]) => (
            <div key={k} className="flex items-center justify-between gap-3 rounded-md border border-border bg-card p-3">
              <div className="flex items-start gap-2">{k === "workbook" ? <FileSpreadsheet className="mt-0.5 size-4 text-primary" /> : <FileText className="mt-0.5 size-4 text-primary" />}
                <div><p className="text-sm font-medium">{label}</p>{desc && <p className="text-xs text-muted-foreground">{desc}</p>}</div></div>
              <Button size="sm" loading={busy === k} onClick={async () => {
                setBusy(k); setError(null);
                try {
                  const r = await api.post<FrReport>(`${FR_API}/runs/${runId}/reports`, { kind: k });
                  await qc.invalidateQueries({ queryKey: ["fr-reports"] });
                  await api.download(`${FR_API}/reports/${r.id}/download`, r.file_name);
                } catch (e) { setError(e instanceof ApiError ? e.message : "Could not generate the report"); } finally { setBusy(null); }
              }}>Generate</Button>
            </div>))}
        </div>
      </Can>
      {error && <Alert tone="danger">{error}</Alert>}
      <div><h3 className="mb-2 text-sm font-semibold">Generated for this run</h3>
        {q.isLoading ? <Spinner /> : q.isError ? <ErrorState error={q.error} /> : <ReportList items={q.data ?? []} />}</div>
    </div>
  );
}
