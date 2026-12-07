import { useQuery } from "@tanstack/react-query";
import { Copy, MessageSquarePlus, Send, Sparkles } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { ErrorState } from "@/components/common";
import { useAiHistory, useAiStatus, useRunAiTask } from "@/components/ai/useAi";
import {
  Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, NativeSelect, Spinner, Table, TBody, TD, TH,
  THead, TR, Textarea,
} from "@/components/ui";
import { api } from "@/lib/api";
import type {
  AiAnalysis, AiPoint, AiThread, AnswerOutput, CommentaryOutput, Likelihood, LongOutstandingOutput, Priority, ReconCalculation,
  ReconSummaryOutput, Reconciliation,
} from "@/lib/types";
import { formatDateTime, formatMoney } from "@/lib/utils";
import { BR_API } from "../api";
import { Tabs } from "./recon";

const AGENT = "bank_reconciliation";
const SUBJECT = "bank_reconciliation.reconciliation";
const LIKELIHOOD: Record<Likelihood, "neutral" | "warning" | "info"> = { low: "neutral", medium: "warning", high: "info" };
const PRIORITY: Record<Priority, "danger" | "warning" | "neutral"> = { high: "danger", medium: "warning", low: "neutral" };
const MAX_QUESTION = 1000;

type Section = "summary" | "commentary" | "long" | "ask";
const TASKS: Record<Exclude<Section, "ask">, { code: string; title: string; description: string; button: string }> = {
  summary: { code: "summarise_reconciliation", title: "Reconciliation summary",
    description: "Where the reconciliation stands, what is still open and what to do next.", button: "Summarise" },
  commentary: { code: "management_commentary", title: "Management commentary",
    description: "Formal commentary for management or the board. Copy it into your pack and edit as needed.", button: "Write commentary" },
  long: { code: "analyse_long_outstanding", title: "Long-outstanding items",
    description: "An assessment of each item older than the long-outstanding threshold or carried from an earlier period.", button: "Analyse items" },
};

/** Figures always come from the reconciliation engine, shown here independently of any AI answer. */
function EngineFigures({ rec }: { rec: Reconciliation }) {
  const q = useQuery({ queryKey: ["calculation", rec.id], queryFn: () => api.get<ReconCalculation>(`${BR_API}/reconciliations/${rec.id}/calculation`) });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const c = q.data;
  if (!c?.available) return <Alert tone="info">Run matching first. The AI assistant works on a matched reconciliation.</Alert>;
  const cur = rec.bank_account.currency;
  const fig = (label: string, v: string | null | undefined) => (
    <div><div className="text-xs text-muted-foreground">{label}</div><div className="num font-medium">{v == null ? "—" : formatMoney(v)}</div></div>);
  return (
    <section aria-label="Figures from the reconciliation" className="rounded-md border border-border bg-muted/30 p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <span>Figures from the reconciliation engine ({cur}), not from the AI</span>
        {c.balanced ? <Badge tone="success">Balanced</Badge> : <Badge tone="warning">Not balanced</Badge>}
      </div>
      <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        {fig("Statement closing", c.statement_closing)}{fig("Adjusted bank balance", c.adjusted_bank)}
        {fig("Adjusted cashbook balance", c.adjusted_cashbook)}{fig("Remaining difference", c.difference)}
      </div>
    </section>
  );
}

function Ids({ ids, labels }: { ids: string[]; labels: Record<string, string> }) {
  if (!ids.length) return null;
  return <span className="mt-0.5 flex flex-wrap gap-1">{ids.map((id) => <Badge key={id} tone="neutral" title={id}>{labels[id] ?? id.slice(0, 8)}</Badge>)}</span>;
}

function Points({ title, points, labels }: { title: string; points: AiPoint[]; labels: Record<string, string> }) {
  if (!points.length) return null;
  return (
    <div><h4 className="font-medium">{title}</h4>
      <ul className="ml-4 list-disc space-y-1">{points.map((p, i) => <li key={i}>{p.statement}<Ids ids={p.transaction_ids} labels={labels} /></li>)}</ul>
    </div>);
}

function List({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return <div><h4 className="font-medium">{title}</h4><ul className="ml-4 list-disc space-y-0.5">{items.map((m, i) => <li key={i}>{m}</li>)}</ul></div>;
}

function Meta({ a }: { a: AiAnalysis<unknown> }) {
  return <p className="text-xs text-muted-foreground">{formatDateTime(a.created_at)} · {a.model ?? a.provider} · {a.disclaimer}</p>;
}

function Notices({ a, again }: { a: AiAnalysis<unknown>; again: string }) {
  return (
    <>
      {a.stale && <Alert tone="info">The reconciliation has changed since this was written. {again} for an up-to-date version.</Alert>}
      {a.warnings.map((w) => <Alert key={w} tone="warning">{w}</Alert>)}
      {a.status === "failed" && <Alert tone="warning">{a.error}</Alert>}
    </>);
}

function TaskPanel<T>({ section, rec, available, children }: {
  section: Exclude<Section, "ask">; rec: Reconciliation; available: boolean;
  children: (output: T, a: AiAnalysis<T>) => ReactNode;
}) {
  const t = TASKS[section];
  const hist = useAiHistory<T>(SUBJECT, rec.id, t.code, null);
  const { run, busy, error, errorTone } = useRunAiTask(AGENT, SUBJECT, rec.id);
  const latest = hist.data?.[0];
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
        <div><CardTitle>{t.title}</CardTitle><CardDescription>{t.description}</CardDescription></div>
        {available && <Button size="sm" variant="outline" loading={busy === t.code} onClick={() => run<T>(t.code)}>
          <Sparkles className="h-4 w-4" />{latest ? "Generate again" : t.button}</Button>}
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {error && <Alert tone={errorTone}>{error}</Alert>}
        {hist.isLoading && <Spinner />}
        {!hist.isLoading && !latest && <p className="text-muted-foreground">Nothing generated yet.</p>}
        {latest && (
          <>
            <Meta a={latest} />
            <Notices a={latest} again="Generate again" />
            {latest.status === "completed" && latest.output && children(latest.output, latest)}
          </>)}
      </CardContent>
    </Card>
  );
}

function SummaryView({ o, a }: { o: ReconSummaryOutput; a: AiAnalysis<ReconSummaryOutput> }) {
  return (
    <div className="space-y-3">
      <p className="font-medium">{o.headline}</p>
      <p>{o.overview}</p>
      <Points title="Key points" points={o.key_points} labels={a.labels} />
      {o.open_issues.length > 0 && (
        <div><h4 className="font-medium">Open issues</h4>
          <ul className="ml-4 list-disc space-y-1">{o.open_issues.map((p, i) => (
            <li key={i}><Badge tone={PRIORITY[p.priority]}>{p.priority}</Badge> {p.statement}<Ids ids={p.transaction_ids} labels={a.labels} /></li>))}</ul></div>)}
      <List title="Next steps" items={o.next_steps} />
      <List title="Evidence still needed" items={o.missing_evidence} />
    </div>);
}

function commentaryText(o: CommentaryOutput) {
  return [o.title, "", ...o.paragraphs.flatMap((p) => [p, ""]),
    ...(o.actions_required.length ? ["Actions required:", ...o.actions_required.map((x) => `- ${x}`)] : [])].join("\n").trim();
}

function CommentaryView({ o, a }: { o: CommentaryOutput; a: AiAnalysis<CommentaryOutput> }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-base font-semibold">{o.title}</h4>
        <Button size="sm" variant="ghost" onClick={async () => {
          try { await navigator.clipboard.writeText(commentaryText(o)); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { setCopied(false); }
        }}><Copy className="h-4 w-4" />{copied ? "Copied" : "Copy text"}</Button>
      </div>
      {o.paragraphs.map((p, i) => <p key={i} className="leading-relaxed">{p}</p>)}
      <Points title="Risks" points={o.risks} labels={a.labels} />
      <List title="Actions required" items={o.actions_required} />
    </div>);
}

function LongView({ o, a }: { o: LongOutstandingOutput; a: AiAnalysis<LongOutstandingOutput> }) {
  return (
    <div className="space-y-3">
      <p>{o.overview}</p>
      {o.items.length > 0 && (
        <div className="overflow-x-auto">
          <Table>
            <THead><TR><TH>Item</TH><TH>Assessment</TH><TH>Possible cause (not verified)</TH><TH>Recommended action</TH><TH>Priority</TH></TR></THead>
            <TBody>{o.items.map((it, i) => (
              <TR key={i}>
                <TD className="align-top"><Ids ids={it.transaction_ids} labels={a.labels} /></TD>
                <TD className="align-top">{it.assessment}</TD>
                <TD className="align-top"><Badge tone={LIKELIHOOD[it.likelihood]}>{it.likelihood}</Badge> {it.likely_cause}</TD>
                <TD className="align-top">{it.recommended_action}</TD>
                <TD className="align-top"><Badge tone={PRIORITY[it.priority]}>{it.priority}</Badge></TD>
              </TR>))}</TBody>
          </Table>
        </div>)}
      <Points title="Patterns" points={o.patterns} labels={a.labels} />
      <List title="Evidence still needed" items={o.missing_evidence} />
    </div>);
}

function AskPanel({ rec, available }: { rec: Reconciliation; available: boolean }) {
  const threads = useQuery({ queryKey: ["ai-threads", SUBJECT, rec.id],
    queryFn: () => api.get<AiThread[]>(`/api/v1/ai/threads?subject_type=${SUBJECT}&subject_id=${rec.id}`) });
  const [thread, setThread] = useState<string | null | undefined>(undefined);   // undefined: newest; null: new conversation
  useEffect(() => { setThread(undefined); }, [rec.id]);
  const current = thread === undefined ? threads.data?.[0]?.thread_id ?? null : thread;
  const turns = useAiHistory<AnswerOutput>(SUBJECT, rec.id, "ask_reconciliation", current, !!current);
  const { run, busy, error, errorTone } = useRunAiTask(AGENT, SUBJECT, rec.id);
  const [question, setQuestion] = useState("");
  const ordered = [...(turns.data ?? [])].reverse();
  const last = ordered[ordered.length - 1];

  const ask = async (q: string) => {
    const r = await run<AnswerOutput>("ask_reconciliation", { question: q, thread_id: current });
    if (r) { setQuestion(""); setThread(r.thread_id ?? null); }
  };

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
        <div><CardTitle>Ask about this reconciliation</CardTitle>
          <CardDescription>Answers come only from this reconciliation's data. The assistant cannot change anything.</CardDescription></div>
        <div className="flex items-center gap-2">
          {(threads.data?.length ?? 0) > 0 && (
            <NativeSelect aria-label="Conversation" value={current ?? ""} onChange={(e) => setThread(e.target.value || null)} className="max-w-[16rem]">
              <option value="">New conversation</option>
              {threads.data!.map((t) => <option key={t.thread_id} value={t.thread_id}>{(t.first_question ?? "").slice(0, 40)} ({t.turns})</option>)}
            </NativeSelect>)}
          {current && <Button size="sm" variant="ghost" onClick={() => setThread(null)}><MessageSquarePlus className="h-4 w-4" />New</Button>}
        </div>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {turns.isLoading && current && <Spinner />}
        {ordered.length === 0 && <p className="text-muted-foreground">Examples: "Why is the reconciliation not balanced?", "Which items are older than 90 days?", "What should I do about cheque CHQ004530?"</p>}
        <ol className="space-y-4" aria-label="Conversation">
          {ordered.map((t) => (
            <li key={t.id} className="space-y-2">
              <p className="ml-auto w-fit max-w-[90%] rounded-md bg-primary/10 px-3 py-2"><span className="sr-only">You asked: </span>{t.question}</p>
              <div className="space-y-2 rounded-md border border-border p-3">
                <Meta a={t} />
                <Notices a={t} again="Ask again" />
                {t.status === "completed" && t.output && (
                  <>
                    {!t.output.answerable_from_data && <Badge tone="warning">Not answerable from the reconciliation data</Badge>}
                    <p className="whitespace-pre-line">{t.output.answer}</p>
                    <Points title="Based on" points={t.output.facts} labels={t.labels} />
                    <List title="Information that is missing" items={t.output.missing_information} />
                  </>)}
              </div>
            </li>))}
        </ol>
        {available ? (
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); if (question.trim()) void ask(question.trim()); }}>
            {last?.status === "completed" && (last.output?.suggested_questions.length ?? 0) > 0 && (
              <div className="flex flex-wrap gap-1">{last.output!.suggested_questions.map((q) => (
                <button key={q} type="button" className="rounded-full border border-border px-2 py-0.5 text-xs hover:bg-muted" onClick={() => setQuestion(q)}>{q}</button>))}</div>)}
            <Textarea aria-label="Your question" rows={2} maxLength={MAX_QUESTION} value={question} placeholder="Ask a question about this reconciliation…"
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && question.trim()) { e.preventDefault(); void ask(question.trim()); } }} />
            {error && <Alert tone={errorTone}>{error}</Alert>}
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>{question.length}/{MAX_QUESTION} · Enter to send, Shift+Enter for a new line</span>
              <Button type="submit" size="sm" loading={busy === "ask_reconciliation"} disabled={!question.trim()}><Send className="h-4 w-4" />Ask</Button>
            </div>
          </form>) : null}
      </CardContent>
    </Card>
  );
}

/** AI assistance for one reconciliation. Shown in the workspace and on the AI Assistant page. */
export function ReconciliationAi({ rec }: { rec: Reconciliation }) {
  const { allowed, status } = useAiStatus();
  const [section, setSection] = useState<Section>("summary");
  if (!allowed) return <Alert tone="info">You do not have access to AI assistance.</Alert>;
  const available = !!status.data?.available;
  return (
    <div className="space-y-4">
      {status.isLoading && <Spinner />}
      {status.data && !available && (
        <Alert tone="info" title="AI assistance is not available">{status.data.reason} Earlier answers are still shown, and everything else works as normal.</Alert>)}
      {!rec.current_run_id ? <Alert tone="info">Run matching first. The AI assistant works on a matched reconciliation.</Alert> : (
        <>
          <EngineFigures rec={rec} />
          <Tabs<Section> value={section} onChange={setSection} tabs={[
            { value: "summary", label: "Summary" }, { value: "commentary", label: "Management commentary" },
            { value: "long", label: "Long-outstanding items" }, { value: "ask", label: "Ask a question" }]} />
          {section === "summary" && <TaskPanel<ReconSummaryOutput> section="summary" rec={rec} available={available}>{(o, a) => <SummaryView o={o} a={a} />}</TaskPanel>}
          {section === "commentary" && <TaskPanel<CommentaryOutput> section="commentary" rec={rec} available={available}>{(o, a) => <CommentaryView o={o} a={a} />}</TaskPanel>}
          {section === "long" && <TaskPanel<LongOutstandingOutput> section="long" rec={rec} available={available}>{(o, a) => <LongView o={o} a={a} />}</TaskPanel>}
          {section === "ask" && <AskPanel rec={rec} available={available} />}
          <p className="text-xs text-muted-foreground">The AI explains; it never changes transactions, matches, adjustments or balances, and it cannot complete a reconciliation. Each request and answer is kept in the audit trail.</p>
        </>)}
    </div>
  );
}
