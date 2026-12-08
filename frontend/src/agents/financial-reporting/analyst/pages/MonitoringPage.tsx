import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Can, ErrorState, PageHeader } from "@/components/common";
import { Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import { frPath } from "../../api";
import { Tabs } from "../../components/common";
import { FR } from "../../types";
import { Freshness, ObservationList, RunAnalysisButton } from "../components/shared";
import { FA_API, type AnalysisBrief, type Kpi, type MonitoringStatus, type Schedule, type TrackedObservation } from "../types";

const TRIGGER = { manual: "Run by a person", scheduled: "Scheduled", new_data: "New data imported", cli: "Command line" } as const;
const STATUS = { completed: ["success", "Completed"], no_new_data: ["neutral", "No new data"], not_possible: ["warning", "Not possible"] } as const;
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

function ScheduleForm({ s }: { s: Schedule }) {
  const qc = useQueryClient();
  const [v, setV] = useState(s);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "success" | "danger"; text: string } | null>(null);
  useEffect(() => setV(s), [s]);
  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      await api.put(`${FA_API}/monitoring/schedule`, { enabled: v.enabled, frequency: v.frequency, time_of_day: v.time_of_day, weekday: Number(v.weekday), day_of_month: Number(v.day_of_month) });
      await qc.invalidateQueries({ queryKey: ["fa"] });
      setMsg({ tone: "success", text: "Schedule saved." });
    } catch (e) { setMsg({ tone: "danger", text: e instanceof ApiError ? e.message : "Could not save the schedule" }); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-3">
      <div className="grid gap-3 md:grid-cols-5">
        <Field label="Scheduled analysis" htmlFor="sc-on"><NativeSelect id="sc-on" value={v.enabled ? "on" : "off"} onChange={(e) => setV({ ...v, enabled: e.target.value === "on" })}>
          <option value="off">Off</option><option value="on">On</option></NativeSelect></Field>
        <Field label="Frequency" htmlFor="sc-freq"><NativeSelect id="sc-freq" value={v.frequency} onChange={(e) => setV({ ...v, frequency: e.target.value as Schedule["frequency"] })}>
          <option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option></NativeSelect></Field>
        <Field label={`Time (${s.time_zone})`} htmlFor="sc-time"><Input id="sc-time" type="time" value={v.time_of_day} onChange={(e) => setV({ ...v, time_of_day: e.target.value })} /></Field>
        {v.frequency === "weekly" && <Field label="Day" htmlFor="sc-day"><NativeSelect id="sc-day" value={v.weekday} onChange={(e) => setV({ ...v, weekday: Number(e.target.value) })}>
          {DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</NativeSelect></Field>}
        {v.frequency === "monthly" && <Field label="Day of the month" htmlFor="sc-dom"><Input id="sc-dom" type="number" min={1} max={28} value={v.day_of_month} onChange={(e) => setV({ ...v, day_of_month: Number(e.target.value) })} /></Field>}
      </div>
      <p className="text-xs text-muted-foreground">Scheduled analyses run on the job runner as {s.run_as ?? "the person who saves the schedule"}. They need the scheduler: <code>python -m app.cli run-scheduler</code> (or <code>run-worker</code>, which also runs it). Automatic analysis of newly imported data, AI commentary and email alerts are switched on or off in Settings.</p>
      <Button loading={busy} onClick={save}>Save schedule</Button>
      {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
    </div>);
}

function KpiDefinitions() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["fa", "kpi-defs"], queryFn: () => api.get<{ definitions: Kpi[]; customised: boolean }>(`${FA_API}/kpi-definitions`) });
  const [text, setText] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ tone: "success" | "danger"; text: string } | null>(null);
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const d = q.data!;
  const save = async (reset = false) => {
    setMsg(null);
    try {
      if (reset) await api.post(`${FA_API}/kpi-definitions/reset`, {});
      else await api.put(`${FA_API}/kpi-definitions`, { definitions: JSON.parse(text ?? "[]") });
      setText(null); await qc.invalidateQueries({ queryKey: ["fa"] });
      setMsg({ tone: "success", text: reset ? "Built-in definitions restored." : "Definitions saved. The next analysis uses them." });
    } catch (e) { setMsg({ tone: "danger", text: e instanceof SyntaxError ? "That is not valid JSON." : e instanceof ApiError ? e.message : "Could not save" }); }
  };
  return (
    <div className="space-y-3">
      <p className="text-sm">{d.customised ? <Badge tone="info">Customised</Badge> : <Badge tone="neutral">Built-in definitions</Badge>} Each indicator names report lines and how they are measured (period, closing or average balance). Unverified indicators are illustrative, not SASRA returns.</p>
      <Table><THead><tr><TH>Code</TH><TH>Indicator</TH><TH>Definition</TH></tr></THead>
        <TBody>{d.definitions.map((k) => <TR key={k.code}><TD className="font-mono text-xs">{k.code}</TD><TD>{k.label}{k.status === "unverified" && <Badge tone="warning" className="ml-1">Unverified</Badge>}</TD><TD className="text-xs text-muted-foreground">{k.definition}</TD></TR>)}</TBody></Table>
      <Can perm={FR.ANALYST_MANAGE}>
        {text == null ? <div className="flex gap-2"><Button variant="outline" onClick={() => setText(JSON.stringify(d.definitions, null, 2))}>Edit definitions</Button>
          {d.customised && <Button variant="ghost" onClick={() => save(true)}>Restore built-in definitions</Button>}</div> : <>
          <label htmlFor="kpi-json" className="text-sm font-medium">Definitions (JSON)</label>
          <Textarea id="kpi-json" rows={14} className="font-mono text-xs" value={text} onChange={(e) => setText(e.target.value)} />
          <div className="flex gap-2"><Button onClick={() => save(false)}>Save definitions</Button><Button variant="ghost" onClick={() => setText(null)}>Cancel</Button></div></>}
      </Can>
      {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
    </div>);
}

export function MonitoringPage() {
  const [tab, setTab] = useState<"history" | "open" | "resolved" | "schedule" | "kpis">("history");
  const st = useQuery({ queryKey: ["fa", "monitoring"], queryFn: () => api.get<MonitoringStatus>(`${FA_API}/monitoring`) });
  const hist = useQuery({ queryKey: ["fa", "analyses"], queryFn: () => api.get<AnalysisBrief[]>(`${FA_API}/analyses`) });
  const open = useQuery({ queryKey: ["fa", "obs", "open"], queryFn: () => api.get<TrackedObservation[]>(`${FA_API}/observations?status=open`), enabled: tab === "open" });
  const resolved = useQuery({ queryKey: ["fa", "obs", "resolved"], queryFn: () => api.get<TrackedObservation[]>(`${FA_API}/observations?status=resolved`), enabled: tab === "resolved" });
  if (st.isLoading) return <Spinner />;
  if (st.isError) return <ErrorState error={st.error} />;
  return (
    <div className="space-y-6">
      <PageHeader title="Monitoring" description="Every analysis is kept. Observations are tracked from one analysis to the next: new, continuing, worsened, improved or resolved. A check that finds no new data changes nothing."
        actions={<Can perm={FR.ANALYST_RUN}><RunAnalysisButton /></Can>} />
      <Card><CardContent className="pt-6"><Freshness m={st.data!} /></CardContent></Card>
      <Tabs label="Monitoring views" value={tab} onChange={setTab} tabs={[["history", "Analysis history"], ["open", `Open observations (${st.data!.open_observations})`], ["resolved", "Resolved"], ["schedule", "Schedule"], ["kpis", "Indicator definitions"]]} />
      {tab === "history" && <Card><CardContent className="pt-6">
        {hist.isLoading ? <Spinner /> : !(hist.data ?? []).length ? <p className="text-sm text-muted-foreground">No analyses yet.</p> :
          <Table><THead><tr><TH>Analysis</TH><TH>When</TH><TH>Trigger</TH><TH>Status</TH><TH>Period</TH><TH>Observations</TH></tr></THead>
            <TBody>{hist.data!.map((a) => { const [tone, label] = STATUS[a.status]; return (
              <TR key={a.id}><TD>{a.status === "completed" ? <Link className="font-medium text-primary hover:underline" to={frPath(`/analyses/${a.id}`)}>Analysis {a.number}</Link> : `Analysis ${a.number}`}</TD>
                <TD className="text-xs">{formatDateTime(a.created_at)}<br />{a.created_by}</TD><TD className="text-xs">{TRIGGER[a.trigger]}</TD>
                <TD><Badge tone={tone}>{label}</Badge>{a.status !== "completed" && <p className="mt-1 max-w-xs text-xs text-muted-foreground">{a.message}</p>}</TD>
                <TD className="text-xs">{a.period_start ? `${a.period_start} to ${a.period_end}` : "—"}{a.run && <div>Run {a.run.number}</div>}</TD>
                <TD className="text-xs">{a.status === "completed" ? `${a.summary.new} new · ${a.summary.continuing} continuing · ${a.summary.resolved} resolved` : "—"}</TD></TR>); })}</TBody></Table>}
      </CardContent></Card>}
      {tab === "open" && <Card><CardHeader><CardTitle>Open observations</CardTitle><CardDescription>Still present in the latest analysis.</CardDescription></CardHeader>
        <CardContent>{open.isLoading ? <Spinner /> : <ObservationList items={open.data ?? []} empty="No open observations." />}
          {(open.data ?? []).some((o) => o.history.length > 1) && <details className="mt-3 text-sm"><summary className="cursor-pointer font-medium">History by observation</summary>
            <ul className="mt-2 space-y-1">{(open.data ?? []).map((o) => <li key={o.key}><b>{o.title}</b>: {o.history.map((h) => `analysis ${h.analysis} ${h.change}${h.severity ? ` (${h.severity})` : ""}`).join(" → ")}</li>)}</ul></details>}
        </CardContent></Card>}
      {tab === "resolved" && <Card><CardHeader><CardTitle>Resolved observations</CardTitle></CardHeader><CardContent>
        {resolved.isLoading ? <Spinner /> : <ObservationList items={resolved.data ?? []} empty="Nothing resolved yet." />}</CardContent></Card>}
      {tab === "schedule" && <Card><CardHeader><CardTitle>Scheduled analysis</CardTitle></CardHeader><CardContent>
        <Can perm={FR.ANALYST_MANAGE} fallback={<p className="text-sm">{st.data!.schedule.enabled ? `${st.data!.schedule.frequency} at ${st.data!.schedule.time_of_day}` : "Off"}</p>}>
          <ScheduleForm s={st.data!.schedule} /></Can></CardContent></Card>}
      {tab === "kpis" && <Card><CardHeader><CardTitle>Indicator definitions</CardTitle></CardHeader><CardContent><KpiDefinitions /></CardContent></Card>}
    </div>);
}
