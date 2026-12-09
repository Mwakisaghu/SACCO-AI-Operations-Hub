import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, GitCompare, History } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { EmptyState, ErrorState, PageHeader } from "@/components/common";
import { Badge, Button, Card, CardContent, Input, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { api } from "@/lib/api";
import { cn, formatDateTime } from "@/lib/utils";
import { FA_API, faPath } from "../api";
import { Fig, RunStatus, Section } from "../components/shared";
import type { Comparison, RunSummary } from "../types";

export function HistoryPage() {
  const nav = useNavigate();
  const [params] = useSearchParams();
  const [status, setStatus] = useState("");
  const [trigger, setTrigger] = useState("");
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<string[]>(params.get("compare") ? [params.get("compare")!] : []);
  const qs = new URLSearchParams({ limit: "200", ...(status && { status }), ...(trigger && { trigger }), ...(search && { search }) });
  const q = useQuery({ queryKey: ["fa-runs", status, trigger, search], queryFn: () => api.get<{ items: RunSummary[]; total: number }>(`${FA_API}/runs?${qs}`) });
  const toggle = (id: string) => setPicked(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id].slice(-2));

  return (
    <div className="space-y-5">
      <PageHeader title="Analysis history" description="Every analysis is kept unchanged with its request, data, skills, result and checks. Reopen one, compare two, or export."
        actions={<Button disabled={picked.length !== 2} onClick={() => nav(faPath(`/compare?a=${picked[0]}&b=${picked[1]}`))}><GitCompare className="size-4" />Compare {picked.length}/2</Button>} />
      <div className="flex flex-wrap gap-3">
        <Input aria-label="Search" placeholder="Search requests and titles" className="w-64" value={search} onChange={(e) => setSearch(e.target.value)} />
        <NativeSelect aria-label="Status" className="w-48" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All statuses</option><option value="completed">Completed</option><option value="completed_with_issues">Check issues</option>
          <option value="failed">Failed</option><option value="skipped">Skipped</option><option value="running">Running</option></NativeSelect>
        <NativeSelect aria-label="Trigger" className="w-44" value={trigger} onChange={(e) => setTrigger(e.target.value)}>
          <option value="">All triggers</option><option value="manual">Manual</option><option value="scheduled">Scheduled</option><option value="rerun">Re-run</option></NativeSelect>
      </div>
      {q.isLoading ? <Spinner /> : q.isError ? <ErrorState error={q.error} /> : !q.data!.items.length ? (
        <Card><EmptyState icon={History} title="No analyses found">Run an analysis from the workspace, or change the filters.</EmptyState></Card>) : (
        <Card><CardContent className="p-0"><div className="overflow-x-auto"><Table>
          <THead><TR><TH className="w-10"><span className="sr-only">Compare</span></TH><TH>#</TH><TH>Analysis</TH><TH>Period</TH><TH>Status</TH><TH>Trigger</TH><TH>By</TH><TH className="text-right">Tokens</TH><TH>Created</TH></TR></THead>
          <TBody>{q.data!.items.map((r) => (
            <TR key={r.id} className={cn(picked.includes(r.id) && "bg-accent/50")}>
              <TD><input type="checkbox" aria-label={`Select analysis ${r.run_number} to compare`} checked={picked.includes(r.id)} onChange={() => toggle(r.id)} disabled={!r.has_model && !["completed", "completed_with_issues"].includes(r.status)} /></TD>
              <TD className="num text-muted-foreground">{r.run_number}</TD>
              <TD className="max-w-md"><Link to={faPath(`/runs/${r.id}`)} className="font-medium hover:underline">{r.title}</Link>
                <p className="truncate text-xs text-muted-foreground">{r.skills.join(" · ")}</p></TD>
              <TD className="text-sm">{r.period ?? "—"}</TD>
              <TD><RunStatus s={r.status} />{r.revised && <Badge tone="info" className="ml-1">revised</Badge>}</TD>
              <TD className="text-sm capitalize">{r.trigger}</TD><TD className="text-sm">{r.created_by ?? "Scheduler"}</TD>
              <TD className="num text-right text-sm">{r.tokens.toLocaleString()}</TD><TD className="whitespace-nowrap text-sm">{formatDateTime(r.created_at)}</TD>
            </TR>))}</TBody>
        </Table></div></CardContent></Card>)}
    </div>);
}

export function ComparePage() {
  const [params] = useSearchParams();
  const a = params.get("a"), b = params.get("b");
  const q = useQuery({ queryKey: ["fa-compare", a, b], enabled: !!a && !!b, queryFn: () => api.get<Comparison>(`${FA_API}/runs/compare?a=${a}&b=${b}`) });
  if (!a || !b) return <p className="text-sm text-muted-foreground">Choose two analyses in the history.</p>;
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const c = q.data!;
  const head = (r: RunSummary) => <div><Link to={faPath(`/runs/${r.id}`)} className="font-medium hover:underline">#{r.run_number} {r.title}</Link><p className="text-xs text-muted-foreground">{r.period} · {formatDateTime(r.created_at)}</p></div>;
  const table = (rows: Comparison["key_metrics"], title: string) => rows.length > 0 && (
    <Section title={title}><div className="overflow-x-auto"><Table>
      <THead><TR><TH>Item</TH><TH className="text-right">#{c.a.run_number}</TH><TH className="text-right">#{c.b.run_number}</TH><TH className="text-right">Change</TH></TR></THead>
      <TBody>{rows.map((r) => <TR key={r.name}><TD>{r.name}</TD><TD className="text-right"><Fig v={r.a} unit={r.unit ?? undefined} /></TD><TD className="text-right"><Fig v={r.b} unit={r.unit ?? undefined} /></TD><TD className="text-right"><Fig v={r.change} unit={r.unit ?? undefined} /></TD></TR>)}</TBody>
    </Table></div></Section>);
  return (
    <div className="space-y-5">
      <Link to={faPath("/history")} className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" />History</Link>
      <PageHeader title="Compare analyses" description={c.same_data ? "Both analyses used the same data: differences come from the request, assumptions or the analysis." : "The analyses used different data."} />
      <div className="grid gap-4 md:grid-cols-2"><Card><CardContent>{head(c.a)}</CardContent></Card><Card><CardContent>{head(c.b)}</CardContent></Card></div>
      {table(c.key_metrics, "Key metrics")}
      {table(c.ratios, "Ratios")}
      <Section title="Risks identified"><div className="grid gap-4 md:grid-cols-2">
        {(["a", "b"] as const).map((k) => <ul key={k} className="list-disc space-y-1 pl-5 text-sm">{c.risks[k].length ? c.risks[k].map((x) => <li key={x}>{x}</li>) : <li className="list-none text-muted-foreground">None</li>}</ul>)}
      </div></Section>
    </div>);
}
