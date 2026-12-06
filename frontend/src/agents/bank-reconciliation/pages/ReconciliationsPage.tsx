import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, Plus } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";
import { Can, EmptyState, ErrorState, PageHeader } from "@/components/common";
import {
  Alert, Badge, Button, Card, Dialog, DialogContent, Field, Input, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { BR, type BankAccount, type Reconciliation } from "@/lib/types";
import { formatDate, formatDateTime, formatMoney } from "@/lib/utils";
import { BR_API, brPath } from "../api";

export const RECON_STATUS: Record<Reconciliation["status"], { label: string; tone: "neutral" | "info" | "warning" | "success" | "danger" }> = {
  draft: { label: "Draft", tone: "neutral" },
  in_progress: { label: "In progress", tone: "info" },
  submitted: { label: "Awaiting review", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Returned", tone: "danger" },
};

const schema = z.object({
  bank_account_id: z.string().min(1, "Choose a bank account"),
  period_start: z.string().min(1, "Required"),
  period_end: z.string().min(1, "Required"),
}).refine((v) => !v.period_start || !v.period_end || v.period_start <= v.period_end,
  { path: ["period_end"], message: "The end date must be on or after the start date" });
type Values = z.infer<typeof schema>;

function NewReconciliation({ accounts, onClose }: { accounts: BankAccount[]; onClose: () => void }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const now = new Date();
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { bank_account_id: accounts.length === 1 ? accounts[0].id : "",
      period_start: iso(new Date(now.getFullYear(), now.getMonth() - 1, 1)),
      period_end: iso(new Date(now.getFullYear(), now.getMonth(), 0)) },
  });
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent title="New reconciliation" description="One reconciliation per bank account and period. Matching uses the statements and cashbooks you have accepted for the period, plus items still outstanding from the previous reconciliation.">
        <form noValidate className="space-y-4" onSubmit={handleSubmit(async (v) => {
          setError(null);
          try {
            const r = await api.post<Reconciliation>(`${BR_API}/reconciliations`, v);
            await qc.invalidateQueries({ queryKey: ["reconciliations"] });
            nav(brPath(`/reconciliations/${r.id}`));
          } catch (e) { setError(e instanceof ApiError ? e.message : "Could not create the reconciliation"); }
        })}>
          {error && <Alert tone="danger">{error}</Alert>}
          <Field label="Bank account" htmlFor="rec-acct" error={errors.bank_account_id?.message}>
            <NativeSelect id="rec-acct" {...register("bank_account_id")}>
              <option value="">Choose…</option>
              {accounts.filter((a) => a.status !== "closed").map((a) => (
                <option key={a.id} value={a.id}>{a.bank_name} · {a.account_number} · {a.account_name}</option>))}
            </NativeSelect>
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Period start" htmlFor="rec-start" error={errors.period_start?.message}>
              <Input id="rec-start" type="date" {...register("period_start")} /></Field>
            <Field label="Period end" htmlFor="rec-end" error={errors.period_end?.message}>
              <Input id="rec-end" type="date" {...register("period_end")} /></Field>
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" loading={isSubmitting}>Create</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function ReconciliationsPage() {
  const [creating, setCreating] = useState(false);
  const [account, setAccount] = useState("");
  const accounts = useQuery({ queryKey: ["bank-accounts"], queryFn: () => api.get<BankAccount[]>(`${BR_API}/bank-accounts`) });
  const recs = useQuery({ queryKey: ["reconciliations", account],
    queryFn: () => api.get<Reconciliation[]>(`${BR_API}/reconciliations${account ? `?bank_account_id=${account}` : ""}`) });
  return (
    <div className="space-y-6">
      <PageHeader title="Reconciliations" description="Match bank statements to the cashbook for each account and period, then review what is left."
        actions={<Can perm={BR.RUN}><Button onClick={() => setCreating(true)} disabled={!accounts.data?.length}><Plus className="h-4 w-4" />New reconciliation</Button></Can>} />
      <div className="flex max-w-sm items-end gap-2">
        <Field label="Bank account" htmlFor="filter-acct" className="flex-1">
          <NativeSelect id="filter-acct" value={account} onChange={(e) => setAccount(e.target.value)}>
            <option value="">All accounts</option>
            {accounts.data?.map((a) => <option key={a.id} value={a.id}>{a.bank_name} · {a.account_number}</option>)}
          </NativeSelect>
        </Field>
      </div>
      <Card>
        {recs.isLoading ? <Spinner /> : recs.error ? <ErrorState error={recs.error} /> : !recs.data?.length ? (
          <EmptyState icon={ClipboardCheck} title="No reconciliations yet">
            Accept a bank statement and a cashbook for the period in the Import Centre, then create a reconciliation.
          </EmptyState>
        ) : (
          <Table>
            <THead><TR><TH>Account</TH><TH>Period</TH><TH>Status</TH><TH>Last run</TH>
              <TH className="text-right">Awaiting review</TH><TH className="text-right">Open exceptions</TH>
              <TH className="text-right">Open value</TH></TR></THead>
            <TBody>
              {recs.data.map((r) => {
                const s = r.current_run?.summary;
                return (
                  <TR key={r.id}>
                    <TD><Link className="font-medium text-primary hover:underline" to={brPath(`/reconciliations/${r.id}`)}>
                      {r.bank_account.bank_name} · {r.bank_account.account_number}</Link>
                      <div className="text-xs text-muted-foreground">{r.bank_account.account_name}</div></TD>
                    <TD className="whitespace-nowrap">{formatDate(r.period_start)} – {formatDate(r.period_end)}</TD>
                    <TD><Badge tone={RECON_STATUS[r.status].tone}>{RECON_STATUS[r.status].label}</Badge></TD>
                    <TD className="text-xs">{r.current_run ? <>Run {r.current_run.run_number} · {formatDateTime(r.current_run.finished_at)}</> : "Not run"}</TD>
                    <TD className="text-right num">{s ? s.pending_review : "—"}</TD>
                    <TD className="text-right num">{s ? s.open_exceptions.bank + s.open_exceptions.book : "—"}</TD>
                    <TD className="text-right num">{s ? formatMoney(s.open_exception_value, r.bank_account.currency) : "—"}</TD>
                  </TR>);
              })}
            </TBody>
          </Table>
        )}
      </Card>
      {creating && accounts.data && <NewReconciliation accounts={accounts.data} onClose={() => setCreating(false)} />}
    </div>
  );
}
