import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowRight, Banknote, ClipboardCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { BR_API, brPath } from "@/agents/bank-reconciliation/api";
import { EmptyState, ErrorState, PageHeader } from "@/components/common";
import { Badge, Card, CardContent, CardHeader, CardTitle, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { useAgents } from "@/lib/agents";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { BR, PERM, type AuditLog, type BankAccount, type ImportBatch, type Page, type StatementRecord } from "@/lib/types";
import { formatDateTime, formatMoney } from "@/lib/utils";

function Kpi({ label, value, hint, to }: { label: string; value: string; hint?: string; to?: string }) {
  const body = (
    <Card className={to ? "h-full hover:border-primary" : "h-full"}><CardContent>
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className="num mt-1 text-2xl font-semibold">{value}</p>
      {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
    </CardContent></Card>
  );
  return to ? <Link to={to}>{body}</Link> : body;
}

/**
 * Hub home. Shows only figures the system holds. Reconciliation KPIs (matches,
 * outstanding value, differences) are not shown as zeros before the reconciliation
 * engine exists, because a zero would read as "balanced".
 */
export function DashboardPage() {
  const { can, membership, user } = useAuth();
  const agents = useAgents();
  const br = agents.data?.find((a) => a.code === "bank_reconciliation");
  const brOn = !!br?.available;
  const accounts = useQuery({ queryKey: ["bank-accounts", ""], queryFn: () => api.get<BankAccount[]>(`${BR_API}/bank-accounts`), enabled: brOn && can(BR.ACCOUNTS_VIEW) });
  const statements = useQuery({ queryKey: ["statements"], queryFn: () => api.get<StatementRecord[]>(`${BR_API}/statements`), enabled: brOn });
  const pending = useQuery({ queryKey: ["imports", "pending"], queryFn: async () => {
    const [a, b] = await Promise.all([api.get<Page<ImportBatch>>(`${BR_API}/imports?status=needs_mapping&limit=1`), api.get<Page<ImportBatch>>(`${BR_API}/imports?status=validated&limit=1`)]);
    return a.total + b.total;
  }, enabled: brOn });
  const activity = useQuery({ queryKey: ["audit", "recent"], queryFn: () => api.get<AuditLog[]>("/api/v1/audit-logs?limit=8"), enabled: can(PERM.AUDIT_VIEW) });
  const list = accounts.data ?? [];
  const st = statements.data ?? [];
  const latest = (acct: string, kind: string) => st.filter((s) => s.bank_account_id === acct && s.kind === kind).sort((a, b) => b.period_end.localeCompare(a.period_end))[0];

  return (
    <>
      <PageHeader title={`Welcome, ${user?.full_name.split(" ")[0] ?? ""}`} description={`${membership?.organisation_name ?? ""} · ${membership?.role_name ?? ""}`} />
      {brOn ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Kpi label="Bank accounts" value={accounts.isLoading ? "…" : String(list.length)} hint={`${list.filter((a) => a.status === "active").length} active`} to={brPath("/bank-accounts")} />
          <Kpi label="Statements accepted" value={statements.isLoading ? "…" : String(st.filter((s) => s.kind === "bank_statement").length)}
            hint={`${st.filter((s) => s.kind === "cashbook").length} cashbook extracts`} />
          <Kpi label="Imports awaiting action" value={pending.isLoading ? "…" : String(pending.data ?? 0)} hint="Needing mapping or acceptance" to={brPath("/imports")} />
          <Kpi label="Reconciliations completed" value="—" hint="Available when the reconciliation engine is enabled" />
        </div>
      ) : (
        <Card><EmptyState icon={ClipboardCheck} title="No operations available"
          action={<Link to="/operations" className="text-sm font-medium text-primary hover:underline">Open the Operations Centre</Link>}>
          Your role or organisation has no agents enabled yet.</EmptyState></Card>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        {brOn && (
          <Card className="lg:col-span-2">
            <CardHeader><div className="flex items-center justify-between"><CardTitle>Bank accounts: latest imports</CardTitle>
              <Link to="/operations" className="inline-flex items-center gap-1 text-sm text-primary hover:underline">All operations<ArrowRight className="size-4" /></Link></div></CardHeader>
            {accounts.isLoading ? <Spinner /> : accounts.isError ? <div className="p-4"><ErrorState error={accounts.error} /></div>
              : list.length === 0 ? (
                <EmptyState icon={Banknote} title="No bank accounts yet"
                  action={can(BR.ACCOUNTS_MANAGE) ? <Link className="text-sm font-medium text-primary hover:underline" to={brPath("/bank-accounts")}>Add a bank account</Link> : undefined}>
                  Bank accounts appear here with their latest statement and cashbook.
                </EmptyState>
              ) : (
                <Table>
                  <THead><tr><TH>Account</TH><TH>Latest statement</TH><TH className="text-right">Statement closing</TH><TH>Latest cashbook</TH><TH>Reconciliation</TH></tr></THead>
                  <TBody>{list.map((a) => {
                    const s = latest(a.id, "bank_statement");
                    const c = latest(a.id, "cashbook");
                    return (
                      <TR key={a.id}>
                        <TD><p className="font-medium">{a.bank_name}</p><p className="num text-xs text-muted-foreground">{a.account_number} · {a.account_name}</p></TD>
                        <TD className="text-sm">{s ? `to ${s.period_end}` : <span className="text-muted-foreground">None</span>}</TD>
                        <TD className="num text-right text-sm">{s ? formatMoney(s.closing_balance, a.currency) : "—"}</TD>
                        <TD className="text-sm">{c ? `to ${c.period_end}` : <span className="text-muted-foreground">None</span>}</TD>
                        <TD><Badge>Not yet reconciled</Badge></TD>
                      </TR>
                    );
                  })}</TBody>
                </Table>
              )}
          </Card>
        )}
        <Card className={brOn ? "" : "lg:col-span-3"}>
          <CardHeader><CardTitle>Recent activity</CardTitle></CardHeader>
          {!can(PERM.AUDIT_VIEW) ? <EmptyState icon={Activity} title="Activity is visible to supervisors, auditors and administrators" />
            : activity.isLoading ? <Spinner /> : !activity.data?.length ? <EmptyState icon={Activity} title="No activity yet" /> : (
              <ul className="divide-y divide-border">
                {activity.data.map((l) => (
                  <li key={l.id} className="px-5 py-3">
                    <p className="text-sm"><code className="text-xs">{l.action}</code></p>
                    <p className="text-xs text-muted-foreground">{l.actor_email ?? "System"} · {formatDateTime(l.occurred_at)}</p>
                  </li>
                ))}
              </ul>
            )}
        </Card>
      </div>
    </>
  );
}
