import { useQuery } from "@tanstack/react-query";
import { Activity, Banknote, ClipboardCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { EmptyState, ErrorState, PageHeader } from "@/components/common";
import { Badge, Card, CardContent, CardHeader, CardTitle, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PERM, type AuditLog, type BankAccount } from "@/lib/types";
import { formatDateTime, formatMoney } from "@/lib/utils";

function Kpi({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card><CardContent>
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className="num mt-1 text-2xl font-semibold">{value}</p>
      {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
    </CardContent></Card>
  );
}

/**
 * Phase 1 dashboard: shows only figures the system actually holds. Reconciliation
 * KPIs (matches, outstanding value, differences) are not displayed as zeros before
 * the reconciliation engine exists, because a zero would read as "balanced".
 */
export function DashboardPage() {
  const { can, membership, user } = useAuth();
  const accounts = useQuery({ queryKey: ["bank-accounts", ""], queryFn: () => api.get<BankAccount[]>("/api/v1/bank-accounts"), enabled: can(PERM.BANK_ACCOUNT_VIEW) });
  const activity = useQuery({ queryKey: ["audit", "recent"], queryFn: () => api.get<AuditLog[]>("/api/v1/audit-logs?limit=8"), enabled: can(PERM.AUDIT_VIEW) });
  const list = accounts.data ?? [];
  const active = list.filter((a) => a.status === "active");
  const unlinked = list.filter((a) => !a.cashbook_account_id && a.status === "active");

  return (
    <>
      <PageHeader title={`Welcome, ${user?.full_name.split(" ")[0] ?? ""}`} description={`${membership?.organisation_name ?? ""} · ${membership?.role_name ?? ""}`} />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi label="Bank accounts" value={accounts.isLoading ? "…" : String(list.length)} hint={`${active.length} active`} />
        <Kpi label="Accounts without GL link" value={accounts.isLoading ? "…" : String(unlinked.length)} hint="Link each account before reconciling" />
        <Kpi label="Reconciliations completed" value="—" hint="Available when the reconciliation engine is enabled" />
        <Kpi label="Awaiting review" value="—" hint="Available when the reconciliation engine is enabled" />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Reconciliation status by bank account</CardTitle></CardHeader>
          {accounts.isLoading ? <Spinner /> : accounts.isError ? <div className="p-4"><ErrorState error={accounts.error} /></div>
            : list.length === 0 ? (
              <EmptyState icon={Banknote} title="No bank accounts yet" action={can(PERM.BANK_ACCOUNT_MANAGE) ? <Link className="text-sm font-medium text-primary hover:underline" to="/bank-accounts">Add a bank account</Link> : undefined}>
                Bank accounts appear here with their latest reconciliation status.
              </EmptyState>
            ) : (
              <Table>
                <THead><tr><TH>Account</TH><TH className="text-right">Opening balance</TH><TH>Last reconciliation</TH></tr></THead>
                <TBody>{list.map((a) => (
                  <TR key={a.id}>
                    <TD><p className="font-medium">{a.bank_name}</p><p className="num text-xs text-muted-foreground">{a.account_number} · {a.account_name}</p></TD>
                    <TD className="num text-right">{formatMoney(a.opening_balance, a.currency)}</TD>
                    <TD><Badge>Not yet reconciled</Badge></TD>
                  </TR>
                ))}</TBody>
              </Table>
            )}
        </Card>
        <Card>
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
      <Card className="mt-6">
        <EmptyState icon={ClipboardCheck} title="Reconciliation metrics">
          Exact matches, suggested matches, unmatched items, outstanding value and remaining differences will appear here once reconciliations are run.
        </EmptyState>
      </Card>
    </>
  );
}
