import { useQuery } from "@tanstack/react-query";
import { ErrorState } from "@/components/common";
import { Card, CardContent, CardDescription, CardHeader, CardTitle, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { api } from "@/lib/api";
import type { AiStatus, AiUsage, AiUsageRow } from "@/lib/types";

const n = (v: number) => v.toLocaleString("en-KE");

function Rows<T extends AiUsageRow>({ label, rows, name }: { label: string; rows: T[]; name: (r: T) => string }) {
  return (
    <div className="overflow-x-auto">
      <Table>
        <THead><TR><TH>{label}</TH><TH className="text-right">Requests</TH><TH className="text-right">Failed</TH>
          <TH className="text-right">Input tokens</TH><TH className="text-right">Output tokens</TH></TR></THead>
        <TBody>
          {rows.length === 0 && <TR><TD colSpan={5} className="text-muted-foreground">No AI requests in this period.</TD></TR>}
          {rows.map((r) => (
            <TR key={name(r)}><TD>{name(r)}</TD><TD className="num text-right">{n(r.calls)}</TD><TD className="num text-right">{n(r.failed)}</TD>
              <TD className="num text-right">{n(r.input_tokens)}</TD><TD className="num text-right">{n(r.output_tokens)}</TD></TR>))}
        </TBody>
      </Table>
    </div>);
}

/** AI usage for administrators: requests and tokens by month, task and person. */
export function AiUsagePanel() {
  const usage = useQuery({ queryKey: ["ai-usage"], queryFn: () => api.get<AiUsage>("/api/v1/ai/usage?months=6") });
  const status = useQuery({ queryKey: ["ai-status"], queryFn: () => api.get<AiStatus>("/api/v1/ai/status"), staleTime: 60_000 });
  const titles = Object.fromEntries((status.data?.tasks ?? []).map((t) => [t.code, t.title]));
  const u = usage.data;
  return (
    <Card>
      <CardHeader>
        <CardTitle>AI usage</CardTitle>
        <CardDescription>Requests to the AI provider and the tokens they used (the provider bills by token). Set a monthly limit in Settings with <code>ai.monthly_token_limit</code>.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        {usage.isLoading && <Spinner />}
        {usage.isError && <ErrorState error={usage.error} />}
        {u && (
          <>
            <p>This month: <b className="num">{n(u.this_month.tokens)}</b> tokens{u.this_month.limit ? <> of a limit of <b className="num">{n(u.this_month.limit)}</b></> : " (no monthly limit)"}.</p>
            <Rows label="Month" rows={u.by_month} name={(r) => r.month} />
            <Rows label="Task" rows={u.by_task} name={(r) => titles[r.task] ?? r.task} />
            <Rows label="Person" rows={u.by_user} name={(r) => r.user} />
            <p className="text-xs text-muted-foreground">Since {u.since}. Months are calendar months in UTC.</p>
          </>)}
      </CardContent>
    </Card>
  );
}
