import { useQuery } from "@tanstack/react-query";
import { FileBarChart } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { EmptyState, ErrorState, PageHeader } from "@/components/common";
import { Card, CardContent, CardDescription, CardHeader, CardTitle, Field, NativeSelect, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import type { BankAccount, GeneratedReport, Reconciliation, ReportKind } from "@/lib/types";
import { formatDate } from "@/lib/utils";
import { BR_API, brPath } from "../api";
import { ReportHistory, ReportsPanel } from "../components/Reports";
import { RECON_STATUS } from "./ReconciliationsPage";

const KINDS: { value: "" | ReportKind; label: string }[] = [
  { value: "", label: "All reports" }, { value: "reconciliation_workbook", label: "Excel workbooks" },
  { value: "reconciliation_statement_pdf", label: "PDF statements" }, { value: "exception_report_pdf", label: "PDF exception reports" },
  { value: "bc_general_journal", label: "Business Central journals" }];

export function ReportsPage() {
  const recs = useQuery({ queryKey: ["reconciliations", ""], queryFn: () => api.get<Reconciliation[]>(`${BR_API}/reconciliations`) });
  const accounts = useQuery({ queryKey: ["bank-accounts"], queryFn: () => api.get<BankAccount[]>(`${BR_API}/bank-accounts`) });
  const [chosen, setChosen] = useState("");
  const [account, setAccount] = useState("");
  const [kind, setKind] = useState<"" | ReportKind>("");
  const params = new URLSearchParams();
  if (account) params.set("bank_account_id", account);
  if (kind) params.set("kind", kind);
  const all = useQuery({ queryKey: ["reports", "all", account, kind],
    queryFn: () => api.get<GeneratedReport[]>(`${BR_API}/reports${params.toString() ? `?${params}` : ""}`) });
  const list = [...(recs.data ?? [])].filter((r) => r.current_run_id)
    .sort((a, b) => b.period_end.localeCompare(a.period_end) || a.bank_account.bank_name.localeCompare(b.bank_account.bank_name));
  const rec = list.find((r) => r.id === chosen) ?? list[0];
  return (
    <div className="space-y-6">
      <PageHeader title="Reports" description="Excel workbooks, PDF statements and exception reports, and Business Central journal files. Every file is kept with its checksum; nothing is posted to Business Central from here." />
      {recs.isLoading && <Spinner />}
      {recs.isError && <ErrorState error={recs.error} />}
      {recs.data && list.length === 0 && (
        <EmptyState icon={FileBarChart} title="No matched reconciliations yet">Create a reconciliation and run matching first. <Link className="underline" to={brPath("/reconciliations")}>Reconciliations</Link></EmptyState>)}
      {rec && (
        <>
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Reconciliation" htmlFor="rep-rec" className="min-w-[18rem]">
              <NativeSelect id="rep-rec" value={rec.id} onChange={(e) => setChosen(e.target.value)}>
                {list.map((r) => <option key={r.id} value={r.id}>{r.bank_account.bank_name} · {r.bank_account.account_name} · {formatDate(r.period_start)} – {formatDate(r.period_end)} · {RECON_STATUS[r.status].label}</option>)}
              </NativeSelect>
            </Field>
            <Link className="pb-2 text-sm underline" to={brPath(`/reconciliations/${rec.id}`)}>Open the workspace</Link>
          </div>
          <ReportsPanel key={rec.id} rec={rec} />
        </>)}
      <Card>
        <CardHeader><CardTitle className="text-base">All generated reports</CardTitle>
          <CardDescription>Across every reconciliation in this organisation, newest first.</CardDescription></CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-3">
            <Field label="Bank account" htmlFor="rep-acct" className="min-w-[14rem]">
              <NativeSelect id="rep-acct" value={account} onChange={(e) => setAccount(e.target.value)}>
                <option value="">All bank accounts</option>
                {(accounts.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.bank_name} · {a.account_number}</option>)}
              </NativeSelect>
            </Field>
            <Field label="Report" htmlFor="rep-kind" className="min-w-[14rem]">
              <NativeSelect id="rep-kind" value={kind} onChange={(e) => setKind(e.target.value as "" | ReportKind)}>
                {KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
              </NativeSelect>
            </Field>
          </div>
          {all.isLoading ? <Spinner /> : all.isError ? <ErrorState error={all.error} /> : <ReportHistory rows={all.data ?? []} showPeriod />}
        </CardContent>
      </Card>
    </div>
  );
}
