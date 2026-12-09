import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Pencil, Play, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Can, ConfirmDialog, EmptyState, ErrorState, PageHeader } from "@/components/common";
import { Alert, Badge, Button, Card, CardContent, Dialog, DialogContent, Field, Input, NativeSelect, Spinner, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDateTime } from "@/lib/utils";
import { FA_API, faPath } from "../api";
import { RunStatus } from "../components/shared";
import { FA, type Overview, type RunDetail, type RunStatusCode, type Schedule } from "../types";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
interface Form { name: string; request: string; quick_action: string; frequency: Schedule["frequency"]; time_of_day: string; weekday: number; day_of_month: number;
  run_on: string; period_rule: string; on_unchanged: Schedule["on_unchanged"]; enabled: boolean; horizon: string }
const EMPTY: Form = { name: "", request: "", quick_action: "management_report", frequency: "monthly", time_of_day: "07:00", weekday: 0, day_of_month: 5,
  run_on: "", period_rule: "previous_month", on_unchanged: "skip", enabled: true, horizon: "" };

function toForm(s: Schedule): Form {
  return { name: s.name, request: s.request, quick_action: s.quick_action ?? "", frequency: s.frequency, time_of_day: s.time_of_day, weekday: s.weekday ?? 0,
    day_of_month: s.day_of_month ?? 1, run_on: s.run_on ?? "", period_rule: s.period_rule, on_unchanged: s.on_unchanged, enabled: s.enabled,
    horizon: s.parameters.horizon_months ? String(s.parameters.horizon_months) : "" };
}

export function SchedulesPage() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["fa-schedules"], queryFn: () => api.get<Schedule[]>(`${FA_API}/schedules`) });
  const o = useQuery({ queryKey: ["fa-overview"], queryFn: () => api.get<Overview>(`${FA_API}/status`) });
  const [editing, setEditing] = useState<Schedule | "new" | null>(null);
  const [deleting, setDeleting] = useState<Schedule | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["fa-schedules"] });

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try { await fn(); refresh(); } catch (e) { setError(e instanceof ApiError ? e.message : "The action failed"); }
  }

  return (
    <div className="space-y-5">
      <PageHeader title="Scheduled analyses" description="Run an analysis once, daily, weekly or monthly at a set time (organisation time zone). Unchanged data is skipped or summarised; failures are retried and recorded."
        actions={<Can perm={FA.SCHEDULE}><Button onClick={() => setEditing("new")}><Plus className="size-4" />New schedule</Button></Can>} />
      {error && <Alert tone="danger">{error}</Alert>}
      {q.isLoading ? <Spinner /> : q.isError ? <ErrorState error={q.error} /> : !q.data!.length ? (
        <Card><EmptyState icon={CalendarClock} title="No schedules yet" action={can(FA.SCHEDULE) && <Button onClick={() => setEditing("new")}>Create a schedule</Button>}>
          For example, the monthly management report on the 5th at 07:00, using the previous month's trial balance.</EmptyState></Card>) : (
        <div className="grid gap-4 lg:grid-cols-2">{q.data!.map((s) => (
          <Card key={s.id} className={s.enabled ? "" : "opacity-75"}>
            <CardContent className="space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0"><p className="font-semibold">{s.name}</p><p className="text-sm text-muted-foreground">{s.description} · {s.time_zone}</p></div>
                <label className="flex shrink-0 items-center gap-2 text-sm">
                  <input type="checkbox" role="switch" aria-label={`Enable ${s.name}`} checked={s.enabled} disabled={!can(FA.SCHEDULE)}
                    onChange={(e) => act(() => api.post(`${FA_API}/schedules/${s.id}/enabled`, { enabled: e.target.checked }))} />{s.enabled ? "On" : "Off"}</label>
              </div>
              <p className="line-clamp-2 text-sm">{s.request}</p>
              <dl className="grid grid-cols-[120px_1fr] gap-y-1 text-xs">
                <dt className="text-muted-foreground">Data</dt><dd>{s.period_rule_label}</dd>
                <dt className="text-muted-foreground">Unchanged data</dt><dd>{s.on_unchanged === "skip" ? "Skip the run" : "Short monitoring update"}</dd>
                <dt className="text-muted-foreground">Next run</dt><dd>{s.next_run_at ? formatDateTime(s.next_run_at) : "—"}{s.retry_at && <span className="text-warning"> · retry {formatDateTime(s.retry_at)}</span>}</dd>
                <dt className="text-muted-foreground">Last run</dt><dd className="flex flex-wrap items-center gap-1.5">{s.last_run_at ? formatDateTime(s.last_run_at) : "Never"}
                  {s.last_status && <RunStatus s={s.last_status as RunStatusCode} />}
                  {s.last_run_id && <Link className="text-primary hover:underline" to={faPath(`/runs/${s.last_run_id}`)}>open</Link>}</dd>
                {s.last_message && <><dt className="text-muted-foreground">Message</dt><dd>{s.last_message}</dd></>}
                <dt className="text-muted-foreground">Runs as</dt><dd>{s.run_as ?? "—"} · {s.runs} run(s){s.consecutive_failures > 0 && <Badge tone="danger" className="ml-1">{s.consecutive_failures} failure(s) in a row</Badge>}</dd>
              </dl>
              <Can perm={FA.SCHEDULE}><div className="flex flex-wrap gap-2 pt-1">
                {can(FA.RUN) && <Button size="sm" variant="outline" onClick={() => act(async () => { const r = await api.post<RunDetail>(`${FA_API}/schedules/${s.id}/run-now`); nav(faPath(`/runs/${r.id}`)); })}><Play className="size-4" />Run now</Button>}
                <Button size="sm" variant="outline" onClick={() => setEditing(s)}><Pencil className="size-4" />Edit</Button>
                <Button size="sm" variant="ghost" onClick={() => setDeleting(s)}><Trash2 className="size-4" />Delete</Button>
                <Link to={faPath(`/history`)} className="ml-auto self-center text-xs text-primary hover:underline">History</Link>
              </div></Can>
            </CardContent>
          </Card>))}</div>)}
      {editing && o.data && <ScheduleDialog schedule={editing === "new" ? null : editing} overview={o.data} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); refresh(); }} />}
      <ConfirmDialog open={!!deleting} onOpenChange={(v) => !v && setDeleting(null)} title="Delete schedule?" destructive confirmLabel="Delete"
        description="Its past analyses stay in the history." onConfirm={async () => { await act(() => api.delete(`${FA_API}/schedules/${deleting!.id}`)); setDeleting(null); }} />
    </div>);
}

function ScheduleDialog({ schedule, overview, onClose, onSaved }: { schedule: Schedule | null; overview: Overview; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState<Form>(schedule ? toForm(schedule) : EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF({ ...f, [k]: v });

  async function save() {
    setBusy(true); setError(null);
    const body = { name: f.name, request: f.request, quick_action: f.quick_action || null, frequency: f.frequency, time_of_day: f.time_of_day,
      weekday: f.frequency === "weekly" ? f.weekday : null, day_of_month: f.frequency === "monthly" ? f.day_of_month : null,
      run_on: f.frequency === "once" ? f.run_on : null, period_rule: f.period_rule, on_unchanged: f.on_unchanged, enabled: f.enabled,
      parameters: f.horizon ? { horizon_months: Number(f.horizon) } : {} };
    try {
      if (schedule) await api.put(`${FA_API}/schedules/${schedule.id}`, body); else await api.post(`${FA_API}/schedules`, body);
      onSaved();
    } catch (e) { setError(e instanceof ApiError ? e.message : "The schedule could not be saved"); setBusy(false); }
  }

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent title={schedule ? "Edit schedule" : "New schedule"} description="The schedule runs as you, with your permissions." className="max-w-2xl">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" htmlFor="s-name" className="sm:col-span-2"><Input id="s-name" value={f.name} maxLength={150} onChange={(e) => set("name", e.target.value)} placeholder="Monthly board pack" /></Field>
          <Field label="Analysis" htmlFor="s-qa">
            <NativeSelect id="s-qa" value={f.quick_action} onChange={(e) => set("quick_action", e.target.value)}>
              <option value="">Custom request only</option>{overview.quick_actions.map((a) => <option key={a.code} value={a.code}>{a.label}</option>)}</NativeSelect></Field>
          <Field label="Data (period rule)" htmlFor="s-rule">
            <NativeSelect id="s-rule" value={f.period_rule} onChange={(e) => set("period_rule", e.target.value)}>
              {overview.period_rules.filter((r) => r.code !== "dataset").map((r) => <option key={r.code} value={r.code}>{r.label}</option>)}</NativeSelect></Field>
          <Field label="Request" htmlFor="s-req" className="sm:col-span-2" hint="Leave empty to use the analysis above as the request.">
            <Textarea id="s-req" rows={3} value={f.request} maxLength={4000} onChange={(e) => set("request", e.target.value)} /></Field>
          <Field label="Frequency" htmlFor="s-freq">
            <NativeSelect id="s-freq" value={f.frequency} onChange={(e) => set("frequency", e.target.value as Form["frequency"])}>
              <option value="once">Once</option><option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option></NativeSelect></Field>
          <Field label="Time" htmlFor="s-time"><Input id="s-time" type="time" value={f.time_of_day} onChange={(e) => set("time_of_day", e.target.value)} /></Field>
          {f.frequency === "weekly" && <Field label="Day" htmlFor="s-wd"><NativeSelect id="s-wd" value={f.weekday} onChange={(e) => set("weekday", Number(e.target.value))}>{WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</NativeSelect></Field>}
          {f.frequency === "monthly" && <Field label="Day of the month" htmlFor="s-dom"><NativeSelect id="s-dom" value={f.day_of_month} onChange={(e) => set("day_of_month", Number(e.target.value))}>
            {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>{d}</option>)}<option value={0}>Last day</option></NativeSelect></Field>}
          {f.frequency === "once" && <Field label="Date" htmlFor="s-on"><Input id="s-on" type="date" value={f.run_on} onChange={(e) => set("run_on", e.target.value)} /></Field>}
          <Field label="When the data has not changed" htmlFor="s-unch">
            <NativeSelect id="s-unch" value={f.on_unchanged} onChange={(e) => set("on_unchanged", e.target.value as Form["on_unchanged"])}>
              <option value="skip">Skip the run (no cost)</option><option value="monitoring_update">Short monitoring update</option></NativeSelect></Field>
          <Field label="Forecast horizon (optional)" htmlFor="s-h"><NativeSelect id="s-h" value={f.horizon} onChange={(e) => set("horizon", e.target.value)}>
            <option value="">Not set</option>{["3", "6", "12", "24"].map((h) => <option key={h} value={h}>{h} months</option>)}</NativeSelect></Field>
          <label className="flex items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" checked={f.enabled} onChange={(e) => set("enabled", e.target.checked)} />Enabled</label>
        </div>
        {error && <Alert tone="danger" className="mt-4">{error}</Alert>}
        <div className="mt-5 flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={save} disabled={busy || !f.name.trim() || (!f.request.trim() && !f.quick_action)}>{busy ? "Saving…" : "Save schedule"}</Button></div>
      </DialogContent>
    </Dialog>);
}
