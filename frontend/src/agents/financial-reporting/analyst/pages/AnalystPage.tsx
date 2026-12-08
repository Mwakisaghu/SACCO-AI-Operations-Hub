import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquarePlus, Send, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ErrorState, PageHeader } from "@/components/common";
import { useAiHistory, useAiStatus, useRunAiTask } from "@/components/ai/useAi";
import { Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Spinner, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { AiAnalysis, AiThread } from "@/lib/types";
import { formatDateTime } from "@/lib/utils";
import { FR_AGENT, FR_API, frPath } from "../../api";
import { FA_API, FA_WORKSPACE, type AnalysisBrief, type AnalystAnswer, type AnalystReport, type ForecastDetail } from "../types";

export const PROMPTS = [
  "Analyse our financial performance this quarter.",
  "What are the main issues management should address?",
  "Analyse our liquidity position.",
  "Explain why our operating expenses increased.",
  "Prepare a budget-versus-actual summary.",
  "What happens if loan repayments decline by 10%?",
  "What happens if member deposits grow by 8%?",
  "Compare our performance with the previous period.",
];
const PAGES: Record<string, string> = { dashboard: "/intelligence", forecasts: "/forecasts", monitoring: "/monitoring",
  runs: "/runs", validation: "/validation", imports: "/imports" };

function Refs({ refs }: { refs: string[] }) {
  if (!refs.length) return null;
  return <span className="ml-1 inline-flex flex-wrap gap-1">{refs.map((r) => <Badge key={r} tone="neutral">{r}</Badge>)}</span>;
}

type ToolCall = { tool: string; input: Record<string, unknown>; ok: boolean };

function Turn({ a, onAsk, busy, available }: { a: AiAnalysis<AnalystAnswer>; onAsk: (q: string) => void; busy: boolean; available: boolean }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const o = a.output;
  const calls = ((a.context as { tool_calls?: ToolCall[] } | null)?.tool_calls) ?? [];
  const act = async (x: AnalystAnswer["suggested_actions"][number]) => {
    setActionMsg(null);
    try {
      if (x.type === "generate_report" && x.report_kind) {
        const list = await api.get<AnalysisBrief[]>(`${FA_API}/analyses?limit=20`);
        const latest = list.find((l) => l.status === "completed");
        if (!latest) { setActionMsg("Run an analysis first: reports are prepared from a completed analysis."); return; }
        const r = await api.post<AnalystReport>(`${FA_API}/analyses/${latest.id}/reports`, { kind: x.report_kind });
        await api.download(`${FR_API}/reports/${r.id}/download`, r.file_name);
      } else if (x.type === "save_forecast") {
        const f = await api.post<ForecastDetail>(`${FA_API}/forecasts`, { name: x.label, scenarios: [{ code: "base", preset: "base" },
          { code: "requested", name: x.label, preset: x.preset ?? "base", overrides: x.overrides ?? {} }] });
        await qc.invalidateQueries({ queryKey: ["fa"] });
        navigate(frPath(`/forecasts/${f.id}`));
      } else if (x.type === "open_page" && x.page) navigate(frPath(PAGES[x.page] ?? "/intelligence"));
    } catch (e) { setActionMsg(e instanceof ApiError ? e.message : "That action could not be completed"); }
  };
  return (
    <div className="space-y-2 rounded-md border border-border p-3 text-sm">
      <p className="font-medium">{a.question}</p>
      <p className="text-xs text-muted-foreground"><Badge tone="info">AI-generated</Badge> {formatDateTime(a.created_at)} · {a.model ?? a.provider}. Figures come from the reporting, analysis and projection engines; the AI explains them and can be wrong.</p>
      {a.warnings.map((w) => <Alert key={w} tone="warning">{w}</Alert>)}
      {a.status === "failed" && <Alert tone="warning">{a.error}</Alert>}
      {o && <>
        <p className="whitespace-pre-line">{o.answer}</p>
        {!o.answerable_from_data && <Alert tone="info" title="Not fully answerable from the data">{o.missing_information.join(" ")}</Alert>}
        {o.facts.length > 0 && <div><h4 className="font-medium">Facts from the data</h4><ul className="ml-4 list-disc">{o.facts.map((f, i) => <li key={i}>{f.statement}<Refs refs={f.refs} /></li>)}</ul></div>}
        {o.interpretation.length > 0 && <div><h4 className="font-medium">Interpretation (not established fact)</h4><ul className="ml-4 list-disc">{o.interpretation.map((f, i) => <li key={i}>{f.statement}<Refs refs={f.refs} /></li>)}</ul></div>}
        {o.recommendations.length > 0 && <div><h4 className="font-medium">Recommendations</h4><ul className="ml-4 list-disc">{o.recommendations.map((r, i) =>
          <li key={i}><Badge tone={r.priority === "high" ? "danger" : r.priority === "medium" ? "warning" : "neutral"}>{r.priority}</Badge> {r.action}. <span className="text-muted-foreground">{r.rationale}</span><Refs refs={r.refs} /></li>)}</ul></div>}
        {o.missing_information.length > 0 && o.answerable_from_data && <p className="text-xs text-muted-foreground">Missing: {o.missing_information.join("; ")}</p>}
        {o.suggested_actions.length > 0 && <div className="flex flex-wrap gap-2">{o.suggested_actions.map((x, i) =>
          <Button key={i} size="sm" variant="outline" onClick={() => act(x)}>{x.label}</Button>)}</div>}
        {actionMsg && <Alert tone="warning">{actionMsg}</Alert>}
        {o.suggested_questions.length > 0 && <div className="flex flex-wrap gap-1">{o.suggested_questions.map((s) =>
          <Button key={s} size="sm" variant="ghost" disabled={!available || busy} onClick={() => onAsk(s)}>{s}</Button>)}</div>}
      </>}
      {calls.length > 0 && <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">Data the analyst used ({calls.length} tool call{calls.length === 1 ? "" : "s"})</summary>
        <ul className="mt-1 ml-4 list-disc">{calls.map((c, i) => <li key={i}>{c.tool}({Object.keys(c.input).length ? JSON.stringify(c.input) : ""}){c.ok ? "" : " (failed)"}</li>)}</ul></details>}
    </div>);
}

export function AnalystPage() {
  const { membership } = useAuth();
  const org = membership?.organisation_id ?? "";
  const { status } = useAiStatus();
  const available = !!status.data?.available;
  const [question, setQuestion] = useState("");
  const [thread, setThread] = useState<string | null | undefined>(undefined);
  const threads = useQuery({ queryKey: ["ai-threads", FA_WORKSPACE, org], enabled: !!org,
    queryFn: () => api.get<AiThread[]>(`/api/v1/ai/threads?subject_type=${FA_WORKSPACE}&subject_id=${org}`) });
  useEffect(() => { if (thread === undefined && threads.data) setThread(threads.data[0]?.thread_id ?? null); }, [threads.data, thread]);
  const hist = useAiHistory<AnalystAnswer>(FA_WORKSPACE, org, "analyst_chat", thread ?? null, !!thread);
  const { run, busy, error, errorTone } = useRunAiTask(FR_AGENT, FA_WORKSPACE, org);
  const turns = thread ? [...(hist.data ?? [])].reverse() : [];
  const ask = async (q: string) => {
    if (!q.trim()) return;
    const r = await run<AnalystAnswer>("analyst_chat", { question: q.trim(), thread_id: thread ?? null });
    if (r) { setThread(r.thread_id ?? null); setQuestion(""); }
  };
  return (
    <div className="space-y-6">
      <PageHeader title="Financial analyst" description="Ask questions in plain language. The analyst uses your organisation's runs, analyses and forecasts through controlled, read-only tools. It cannot change any figure." />
      {status.data && !available && <Alert tone="info" title="AI assistance is not available">{status.data.reason} Every figure, analysis, forecast and report still works without it.</Alert>}
      <div className="grid gap-6 lg:grid-cols-[1fr_18rem]">
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
            <div><CardTitle>Conversation</CardTitle><CardDescription>The analyst already knows the latest run, analysis and forecasts: there is no need to repeat them.</CardDescription></div>
            {thread && <Button size="sm" variant="ghost" onClick={() => setThread(null)}><MessageSquarePlus className="size-4" />New conversation</Button>}
          </CardHeader>
          <CardContent className="space-y-3">
            {hist.isLoading && thread && <Spinner />}
            {hist.isError && <ErrorState error={hist.error} />}
            {turns.map((a) => <Turn key={a.id} a={a} onAsk={ask} busy={!!busy} available={available} />)}
            {!turns.length && <div className="flex flex-wrap gap-2">{PROMPTS.map((p) =>
              <Button key={p} size="sm" variant="outline" disabled={!available || !!busy} onClick={() => ask(p)}><Sparkles className="size-3" />{p}</Button>)}</div>}
            {error && <Alert tone={errorTone}>{error}</Alert>}
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(question); }}>
              <label htmlFor="fa-question" className="sr-only">Question</label>
              <Textarea id="fa-question" rows={2} maxLength={1000} value={question} onChange={(e) => setQuestion(e.target.value)}
                placeholder="For example: Are we likely to achieve our annual surplus target?" disabled={!available} />
              <Button type="submit" loading={busy === "analyst_chat"} disabled={!available || !question.trim()}><Send className="size-4" />Ask</Button>
            </form>
          </CardContent>
        </Card>
        <Card><CardHeader><CardTitle>Earlier conversations</CardTitle></CardHeader><CardContent>
          {threads.isLoading ? <Spinner /> : !(threads.data ?? []).length ? <p className="text-sm text-muted-foreground">None yet.</p> :
            <ul className="space-y-1 text-sm">{threads.data!.map((t) => (
              <li key={t.thread_id}><button type="button" className={`w-full rounded px-2 py-1 text-left hover:bg-muted ${thread === t.thread_id ? "bg-muted font-medium" : ""}`}
                onClick={() => setThread(t.thread_id)}>{t.first_question}<span className="block text-xs text-muted-foreground">{t.turns} turn{t.turns === 1 ? "" : "s"} · {formatDateTime(t.last_at)}</span></button></li>))}</ul>}
        </CardContent></Card>
      </div>
    </div>);
}
