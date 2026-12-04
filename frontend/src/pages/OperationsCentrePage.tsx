import { ArrowRight, Blocks, Lock } from "lucide-react";
import { Link } from "react-router-dom";
import { agentUi } from "@/agents/registry";
import { EmptyState, ErrorState, PageHeader } from "@/components/common";
import { Badge, Card, CardContent, Spinner } from "@/components/ui";
import { useAgents } from "@/lib/agents";

// Shown so staff can see the roadmap; these agents are not built yet and offer no actions.
const PLANNED = [
  "Loan Repayment Reconciliation", "Financial Reporting", "Loan Portfolio Monitoring", "SASRA Reporting Assistant",
  "Audit Preparation", "Data Quality and Validation",
];

export function OperationsCentrePage() {
  const agents = useAgents();
  return (
    <>
      <PageHeader title="Operations Centre"
        description="Choose an operation. Each agent follows the same flow: upload files, validate, configure, run, review, approve where required, and download the results." />
      {agents.isLoading ? <Spinner /> : agents.isError ? <ErrorState error={agents.error} /> : !agents.data?.length ? (
        <Card><EmptyState icon={Blocks} title="No agents installed" /></Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {agents.data.map((a) => {
            const ui = agentUi(a.code);
            const home = ui?.nav[0]?.path ?? "";
            const body = (
              <Card className={a.available ? "h-full transition-colors hover:border-primary" : "h-full opacity-75"}>
                <CardContent className="flex h-full flex-col gap-3 py-5">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{a.category}</p>
                      <h2 className="text-lg font-semibold">{a.name}</h2>
                    </div>
                    {a.available ? <Badge tone="success">Available</Badge> : !a.enabled ? <Badge>Not enabled</Badge> : <Badge tone="warning"><Lock className="size-3" />No access</Badge>}
                  </div>
                  <p className="text-sm text-muted-foreground">{a.summary}</p>
                  <ol className="flex flex-wrap gap-1.5 text-xs">
                    {a.workflow.map((s, i) => <li key={s} className="rounded-full bg-muted px-2 py-0.5">{i + 1}. {s}</li>)}
                  </ol>
                  {a.available && ui && <span className="mt-auto inline-flex items-center gap-1 pt-2 text-sm font-medium text-primary">Open {a.name}<ArrowRight className="size-4" /></span>}
                  {!a.enabled && <p className="mt-auto pt-2 text-xs text-muted-foreground">An administrator can enable this agent under Administration.</p>}
                </CardContent>
              </Card>
            );
            return a.available && ui ? <Link key={a.code} to={`/agents/${a.slug}${home}`} className="block">{body}</Link> : <div key={a.code}>{body}</div>;
          })}
        </div>
      )}
      <Card className="mt-6">
        <CardContent className="py-4">
          <p className="text-sm font-medium">Planned agents</p>
          <p className="mt-1 text-sm text-muted-foreground">On the roadmap, not yet available: {PLANNED.join(" · ")}.</p>
        </CardContent>
      </Card>
    </>
  );
}
