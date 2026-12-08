import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquarePlus, Save, Send, Sparkles } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { Can } from "@/components/common";
import { useAiHistory, useAiStatus, useRunAiTask } from "@/components/ai/useAi";
import { Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Spinner, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import type { AiAnalysis, AiThread } from "@/lib/types";
import { formatDateTime } from "@/lib/utils";
import { FR_AGENT, FR_API, FR_SUBJECT } from "../api";
import { FR, type Commentary, type RunDetail } from "../types";
import { Amount } from "./common";

type Point = { statement: string; refs: string[] };
type Priority = "high" | "medium" | "low";
const PRIORITY = { high: "danger", medium: "warning", low: "neutral" } as const;

interface SummaryOut { headline: string; overview: string; key_points: Point[]; concerns: (Point & { priority: Priority })[]; data_quality: string[]; next_steps: string[] }
interface CommentaryOut { title: string; sections: Record<string, string>; facts: Point[] }
interface MovementsOut { overview: string; movements: { refs: string[]; movement: string; possible_explanations: string; likelihood: string; evidence_to_check: string }[]; unusual_items: Point[]; missing_information: string[] }
interface QualityOut { overview: string; issues: { refs: string[]; issue: string; why_it_matters: string; steps: string[]; priority: Priority }[]; reliance: string }
interface AnswerOut { answer: string; facts: Point[]; answerable_from_data: boolean; missing_information: string[]; suggested_questions: string[] }

const TASKS = {
  summarise_performance: { title: "Performance summary", description: "Where the SACCO stands this period, the concerns and what to look at next.", button: "Summarise" },
  explain_movements: { title: "Significant movements", description: "Which accounts drive the significant movements and variances, with possible explanations to check.", button: "Explain movements" },
  review_data_quality: { title: "Data quality and exceptions", description: "Groups related validation exceptions and suggests what to fix first.", button: "Review exceptions" },
  management_commentary: { title: "Draft management commentary", description: "A draft for each commentary section. Review it, then copy it into the commentary to edit.", button: "Draft commentary" },
} as const;
type TaskCode = keyof typeof TASKS;

function Refs({ refs }: { refs: string[] }) {
  if (!refs.length) return null;
  return <span className="ml-1 inline-flex flex-wrap gap-1">{refs.map((r) => <Badge key={r} tone="neutral">{r}</Badge>)}</span>;
}
function Points({ title, items }: { title: string; items: Point[] }) {
  if (!items.length) return null;
  return <div><h4 className="font-medium">{title}</h4><ul className="ml-4 list-disc space-y-1">{items.map((p, i) => <li key={i}>{p.statement}<Refs refs={p.refs} /></li>)}</ul></div>;
}
function List({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return <div><h4 className="font-medium">{title}</h4><ul className="ml-4 list-disc">{items.map((x, i) => <li key={i}>{x}</li>)}</ul></div>;
}
function Label({ a }: { a: AiAnalysis<unknown> }) {
  return (
    <div className="space-y-2">
      <p className="text-xs text-muted-foreground"><Badge tone="info">AI-generated</Badge> {formatDateTime(a.created_at)} · {a.model ?? a.provider}. Figures come from the reporting run; the AI explains them and can be wrong.</p>
      {a.stale && <Alert tone="info">The run's data sent to the AI has changed since this was written. Generate again for an up-to-date answer.</Alert>}
      {a.warnings.map((w) => <Alert key={w} tone="warning">{w}</Alert>)}
      {a.status === "failed" && <Alert tone="warning">{a.error}</Alert>}
    </div>
  );
}

/** Engine figures shown independently of any AI answer. */
function Figures({ run }: { run: RunDetail }) {
  const s = run.summary;
  const f = (l: string, v: string | null) => <div><div className="text-xs text-muted-foreground">{l}</div><Amount v={v} strong /></div>;
  return (
    <section aria-label="Figures from the reporting engine" className="rounded-md border border-border bg-muted/30 p-3">
      <p className="mb-2 text-xs text-muted-foreground">Figures from the reporting engine ({run.currency}), not from the AI</p>
      <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        {f("Total assets", s.total_assets)}{f("Total liabilities", s.total_liabilities)}{f("Total equity", s.total_equity)}{f("Net surplus", s.net_surplus)}
      </div>
    </section>);
}

function TaskCard<T>({ run, code, available, children }: { run: RunDetail; code: TaskCode; available: boolean; children: (o: T, a: AiAnalysis<T>) => ReactNode }) {
  const t = TASKS[code];
  const hist = useAiHistory<T>(FR_SUBJECT, run.id, code, null);
  const { run: go, busy, error, errorTone } = useRunAiTask(FR_AGENT, FR_SUBJECT, run.id);
  const latest = hist.data?.[0];
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
        <div><CardTitle>{t.title}</CardTitle><CardDescription>{t.description}</CardDescription></div>
        {available && <Button size="sm" variant="outline" loading={busy === code} onClick={() => go<T>(code)}><Sparkles className="size-4" />{latest ? "Generate again" : t.button}</Button>}
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {error && <Alert tone={errorTone}>{error}</Alert>}
        {hist.isLoading && <Spinner />}
        {!hist.isLoading && !latest && <p className="text-muted-foreground">Nothing generated yet.</p>}
        {latest && <><Label a={latest} />{latest.status === "completed" && latest.output && children(latest.output, latest)}</>}
      </CardContent>
    </Card>);
}

function Ask({ run, available }: { run: RunDetail; available: boolean }) {
  const [question, setQuestion] = useState("");
  const [thread, setThread] = useState<string | null | undefined>(undefined);  // undefined: not chosen; null: new
  const threads = useQuery({ queryKey: ["ai-threads", FR_SUBJECT, run.id],
    queryFn: () => api.get<AiThread[]>(`/api/v1/ai/threads?subject_type=${FR_SUBJECT}&subject_id=${run.id}`) });
  useEffect(() => { if (thread === undefined && threads.data) setThread(threads.data[0]?.thread_id ?? null); }, [threads.data, thread]);
  const hist = useAiHistory<AnswerOut>(FR_SUBJECT, run.id, "ask_financials", thread ?? null, !!thread);
  const { run: go, busy, error, errorTone } = useRunAiTask(FR_AGENT, FR_SUBJECT, run.id);
  const turns = thread ? [...(hist.data ?? [])].reverse() : [];
  const ask = async (q: string) => {
    const r = await go<AnswerOut>("ask_financials", { question: q, thread_id: thread ?? null });
    if (r) { setThread(r.thread_id ?? null); setQuestion(""); }
  };
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
        <div><CardTitle>Ask about these statements</CardTitle><CardDescription>For example: Why did operating expenses increase? Which accounts drove administrative expenses? Which branch had the highest surplus?</CardDescription></div>
        {thread && <Button size="sm" variant="ghost" onClick={() => setThread(null)}><MessageSquarePlus className="size-4" />New conversation</Button>}
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {turns.map((a) => (
          <div key={a.id} className="space-y-1 rounded-md border border-border p-3">
            <p className="font-medium">{a.question}</p>
            <Label a={a} />
            {a.output && <>
              <p className="whitespace-pre-line">{a.output.answer}</p>
              {!a.output.answerable_from_data && <Alert tone="info">The run's data cannot fully answer this. {a.output.missing_information.join(" ")}</Alert>}
              <Points title="Based on" items={a.output.facts} />
              {a.output.suggested_questions.length > 0 && <div className="flex flex-wrap gap-1">{a.output.suggested_questions.map((s) =>
                <Button key={s} size="sm" variant="outline" disabled={!available || !!busy} onClick={() => ask(s)}>{s}</Button>)}</div>}
            </>}
          </div>))}
        {error && <Alert tone={errorTone}>{error}</Alert>}
        {available && (
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (question.trim()) ask(question.trim()); }}>
            <Textarea aria-label="Your question" value={question} maxLength={1000} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask a question about this run" className="min-h-10" />
            <Button type="submit" loading={busy === "ask_financials"} disabled={!question.trim()}><Send className="size-4" />Ask</Button>
          </form>)}
      </CardContent>
    </Card>);
}

export function CommentaryEditor({ run }: { run: RunDetail }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["fr-commentary", run.id], queryFn: () => api.get<Commentary[]>(`${FR_API}/runs/${run.id}/commentary`) });
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (q.data) setDrafts(Object.fromEntries(q.data.map((c) => [c.section, c.body]))); }, [q.data]);
  if (q.isLoading) return <Spinner />;
  return (
    <Card>
      <CardHeader><CardTitle>Management commentary</CardTitle>
        <CardDescription>Included in the PDF statements, the pack and the Excel workbook. Each section shows whether a person wrote it or it came from the AI.</CardDescription></CardHeader>
      <CardContent className="space-y-4">
        {error && <Alert tone="danger">{error}</Alert>}
        {q.data?.map((c) => (
          <div key={c.section} className="space-y-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label htmlFor={`com-${c.section}`} className="text-sm font-medium">{c.title}</label>
              {c.origin && <Badge tone={c.origin === "user" ? "neutral" : "info"}>{c.origin_label}</Badge>}
            </div>
            <Can perm={FR.COMMENTARY_EDIT} fallback={<p className="whitespace-pre-line text-sm">{c.body || "—"}</p>}>
              <Textarea id={`com-${c.section}`} value={drafts[c.section] ?? ""} maxLength={8000} className="min-h-24"
                onChange={(e) => setDrafts((d) => ({ ...d, [c.section]: e.target.value }))} />
              <div className="flex justify-end">
                <Button size="sm" variant="outline" disabled={(drafts[c.section] ?? "") === c.body} loading={busy === c.section} onClick={async () => {
                  setBusy(c.section); setError(null);
                  try {
                    await api.put(`${FR_API}/runs/${run.id}/commentary/${c.section}`, { body: drafts[c.section] ?? "" });
                    await qc.invalidateQueries({ queryKey: ["fr-commentary", run.id] });
                    await qc.invalidateQueries({ queryKey: ["fr-reports"] });
                  } catch (e) { setError(e instanceof ApiError ? e.message : "Could not save"); } finally { setBusy(null); }
                }}><Save className="size-4" />Save</Button>
              </div>
            </Can>
          </div>))}
      </CardContent>
    </Card>);
}

function UseDraft({ run, analysisId }: { run: RunDetail; analysisId: string }) {
  const qc = useQueryClient();
  const [msg, setMsg] = useState<string | null>(null);
  const copy = async (overwrite: boolean) => {
    try {
      await api.post(`${FR_API}/runs/${run.id}/commentary/from-ai`, { analysis_id: analysisId, overwrite });
      await qc.invalidateQueries({ queryKey: ["fr-commentary", run.id] });
      setMsg(overwrite ? "Copied into every section." : "Copied into the empty sections. Sections that already had text were kept.");
    } catch (e) { setMsg(e instanceof ApiError ? e.message : "Could not copy"); }
  };
  return (
    <Can perm={FR.COMMENTARY_EDIT}>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={() => copy(false)}>Use in commentary</Button>
        <Button size="sm" variant="outline" onClick={() => copy(true)}>Replace all sections</Button>
        {msg && <span className="text-xs text-muted-foreground">{msg}</span>}
      </div>
    </Can>);
}

export function AiPanel({ run }: { run: RunDetail }) {
  const { allowed, status } = useAiStatus();
  const available = !!status.data?.available;
  return (
    <div className="space-y-4">
      <Figures run={run} />
      {!allowed ? <Alert tone="info">Your role does not include AI assistance. The statements and reports work without it.</Alert>
        : status.data && !available && <Alert tone="info" title="AI assistance is not available">{status.data.reason} Every other part of financial reporting works without it; earlier answers are still shown.</Alert>}
      {allowed && <>
        <TaskCard<SummaryOut> run={run} code="summarise_performance" available={available}>{(o) => (
          <><p className="font-medium">{o.headline}</p><p className="whitespace-pre-line">{o.overview}</p>
            <Points title="Key points" items={o.key_points} />
            {o.concerns.length > 0 && <div><h4 className="font-medium">Concerns</h4><ul className="space-y-1">{o.concerns.map((c, i) =>
              <li key={i}><Badge tone={PRIORITY[c.priority]}>{c.priority}</Badge> {c.statement}<Refs refs={c.refs} /></li>)}</ul></div>}
            <List title="Data quality" items={o.data_quality} /><List title="Next steps" items={o.next_steps} /></>)}</TaskCard>
        <TaskCard<MovementsOut> run={run} code="explain_movements" available={available}>{(o) => (
          <><p>{o.overview}</p>
            {o.movements.map((m, i) => <div key={i} className="rounded-md border border-border p-2"><p className="font-medium">{m.movement}<Refs refs={m.refs} /></p>
              <p><span className="text-muted-foreground">Possible explanations ({m.likelihood} likelihood):</span> {m.possible_explanations}</p>
              <p className="text-xs text-muted-foreground">To check: {m.evidence_to_check}</p></div>)}
            <Points title="Unusual items" items={o.unusual_items} /><List title="Missing information" items={o.missing_information} /></>)}</TaskCard>
        <TaskCard<QualityOut> run={run} code="review_data_quality" available={available}>{(o) => (
          <><p>{o.overview}</p>
            {o.issues.map((x, i) => <div key={i} className="rounded-md border border-border p-2"><p className="font-medium"><Badge tone={PRIORITY[x.priority]}>{x.priority}</Badge> {x.issue}<Refs refs={x.refs} /></p>
              <p className="text-muted-foreground">{x.why_it_matters}</p><List title="Steps" items={x.steps} /></div>)}
            <p><span className="font-medium">Reliance:</span> {o.reliance}</p></>)}</TaskCard>
        <TaskCard<CommentaryOut> run={run} code="management_commentary" available={available}>{(o, a) => (
          <><p className="font-medium">{o.title}</p>
            {Object.entries(o.sections).map(([k, v]) => <div key={k}><h4 className="font-medium capitalize">{k.replace(/_/g, " ")}</h4><p className="whitespace-pre-line">{v}</p></div>)}
            <UseDraft run={run} analysisId={a.id} /></>)}</TaskCard>
        <Ask run={run} available={available} />
      </>}
      <CommentaryEditor run={run} />
    </div>);
}
