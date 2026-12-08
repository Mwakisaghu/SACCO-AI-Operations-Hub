import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Can, ConfirmDialog, ErrorState, PageHeader } from "@/components/common";
import { Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, Spinner, Table, TBody, TD, TH, THead, TR, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import { FR_API } from "../api";
import { Tabs } from "../components/common";
import { FR } from "../types";

interface TLine { code: string; label: string; kind: string; level?: number; nature?: string; sum_of?: string[]; cash_flow?: string }
interface Template { version: string; is_default: boolean; updated_at: string | null; change_note: string | null;
  config: { name: string; statements: Record<"sfp" | "sci", { title: string; lines: TLine[] }>; loan_classification: { validation_status: string; note: string; bands: { class: string; min_days: number }[]; non_performing: string[]; provision_rates: Record<string, string> };
    indicators: { code: string; label: string; note?: string }[]; schedules: { code: string; title: string; lines: string[] }[] } & Record<string, unknown> }

export function TemplatePage() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["fr-template"], queryFn: () => api.get<Template>(`${FR_API}/template`) });
  const versions = useQuery({ queryKey: ["fr-template-versions"], queryFn: () => api.get<{ version: string; change_note: string | null; created_at: string; is_current: boolean }[]>(`${FR_API}/template/versions`) });
  const [tab, setTab] = useState<"sfp" | "sci" | "loans" | "advanced">("sfp");
  const [labels, setLabels] = useState<Record<string, string>>({});
  const [bands, setBands] = useState<Template["config"]["loan_classification"] | null>(null);
  const [json, setJson] = useState("");
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<{ tone: "success" | "danger"; text: string; problems?: string[] } | null>(null);
  const [reset, setReset] = useState(false);
  useEffect(() => { if (q.data) { setLabels({}); setBands(structuredClone(q.data.config.loan_classification)); setJson(JSON.stringify(q.data.config, null, 2)); } }, [q.data]);
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const t = q.data!;
  const save = async (config: Template["config"]) => {
    setMsg(null);
    try {
      await api.put(`${FR_API}/template`, { config, note: note || null });
      await qc.invalidateQueries({ queryKey: ["fr-template"] }); await qc.invalidateQueries({ queryKey: ["fr-template-versions"] }); await qc.invalidateQueries({ queryKey: ["fr-mappings"] });
      setNote(""); setMsg({ tone: "success", text: "Saved as a new version. New runs use it; earlier runs keep the version they used." });
    } catch (e) {
      setMsg({ tone: "danger", text: e instanceof ApiError ? e.message : "Could not save", problems: e instanceof ApiError ? (e.details.problems as string[] | undefined) : undefined });
    }
  };
  const withLabels = () => {
    const c = structuredClone(t.config);
    for (const st of ["sfp", "sci"] as const) for (const l of c.statements[st].lines) if (labels[l.code]) l.label = labels[l.code];
    if (bands) c.loan_classification = bands;
    return c;
  };
  return (
    <div className="space-y-5">
      <PageHeader title="Reporting template" description="The structure of the statements, schedules, indicators and loan classification. Every change is saved as a new version and checked first, so totals still add up and the cash flow still reconciles."
        actions={<Badge tone={t.is_default ? "neutral" : "info"}>{t.version}{t.is_default ? " (built-in default)" : ""}</Badge>} />
      <Alert tone="warning" title="Regulatory content is unverified">The loan classification bands, non-performing classes and the indicators are illustrative. Check them against the current SASRA requirements before relying on them. Nothing here claims regulatory compliance.</Alert>
      {msg && <Alert tone={msg.tone}>{msg.text}{msg.problems && <ul className="ml-4 mt-1 list-disc">{msg.problems.map((p) => <li key={p}>{p}</li>)}</ul>}</Alert>}
      <Tabs label="Template sections" value={tab} onChange={setTab} tabs={[["sfp", "Financial position"], ["sci", "Comprehensive income"], ["loans", "Loan classification"], ["advanced", "Advanced (JSON)"]]} />
      {(tab === "sfp" || tab === "sci") && <Card><CardHeader><CardTitle>{t.config.statements[tab].title}</CardTitle><CardDescription>Rename lines here. Add or remove lines, change totals or cash flow treatment in Advanced.</CardDescription></CardHeader>
        <CardContent><Table><THead><tr><TH>Code</TH><TH>Label</TH><TH>Kind</TH><TH>Details</TH></tr></THead>
          <TBody>{t.config.statements[tab].lines.map((l) => (
            <TR key={l.code}><TD className="font-mono text-xs">{l.code}</TD>
              <TD><Can perm={FR.TEMPLATE_MANAGE} fallback={<span>{l.label}</span>}><Input aria-label={`Label for ${l.code}`} value={labels[l.code] ?? l.label} style={{ marginLeft: `${(l.level ?? 0) * 0.75}rem` }}
                className={l.kind !== "line" ? "font-semibold" : ""} onChange={(e) => setLabels((x) => ({ ...x, [l.code]: e.target.value }))} /></Can></TD>
              <TD className="text-xs">{l.kind}</TD>
              <TD className="text-xs text-muted-foreground">{l.sum_of ? `= ${l.sum_of.join(" + ")}` : [l.nature, l.cash_flow && `cash flow: ${l.cash_flow}`].filter(Boolean).join(" · ")}</TD></TR>))}</TBody></Table></CardContent></Card>}
      {tab === "loans" && bands && <Card><CardHeader><CardTitle>Loan classification ({bands.validation_status})</CardTitle><CardDescription>{bands.note}</CardDescription></CardHeader>
        <CardContent className="space-y-3"><Table><THead><tr><TH>Class</TH><TH>From days in arrears</TH><TH>Non-performing</TH><TH>Provision rate (0 to 1, optional)</TH></tr></THead>
          <TBody>{bands.bands.map((b, i) => (
            <TR key={i}><TD><Input aria-label="Class" value={b.class} onChange={(e) => setBands({ ...bands, bands: bands.bands.map((x, j) => j === i ? { ...x, class: e.target.value } : x) })} /></TD>
              <TD><Input aria-label="From days" inputMode="numeric" value={String(b.min_days)} disabled={i === 0} onChange={(e) => setBands({ ...bands, bands: bands.bands.map((x, j) => j === i ? { ...x, min_days: Number.parseInt(e.target.value || "0", 10) } : x) })} /></TD>
              <TD><input type="checkbox" aria-label="Non-performing" checked={bands.non_performing.includes(b.class)} onChange={(e) => setBands({ ...bands, non_performing: e.target.checked ? [...bands.non_performing, b.class] : bands.non_performing.filter((c) => c !== b.class) })} /></TD>
              <TD><Input aria-label="Provision rate" value={bands.provision_rates[b.class] ?? ""} onChange={(e) => { const r = { ...bands.provision_rates }; if (e.target.value) r[b.class] = e.target.value; else delete r[b.class]; setBands({ ...bands, provision_rates: r }); }} /></TD></TR>))}</TBody></Table></CardContent></Card>}
      {tab === "advanced" && <Card><CardHeader><CardTitle>Template as JSON</CardTitle><CardDescription>The full structure. The server checks every total, the cash flow attributes and the equity columns before saving; problems are listed above if any.</CardDescription></CardHeader>
        <CardContent><Textarea aria-label="Template JSON" className="min-h-[28rem] font-mono text-xs" value={json} onChange={(e) => setJson(e.target.value)} /></CardContent></Card>}
      <Can perm={FR.TEMPLATE_MANAGE}><div className="flex flex-wrap items-end gap-3">
        <Field label="Change note" htmlFor="tn"><Input id="tn" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} placeholder="What changed and why" /></Field>
        <Button onClick={() => { if (tab === "advanced") { try { save(JSON.parse(json)); } catch { setMsg({ tone: "danger", text: "The JSON is not valid." }); } } else save(withLabels()); }}>Save new version</Button>
        <Button variant="outline" onClick={() => setReset(true)}>Reset to the built-in default</Button>
      </div></Can>
      <Card><CardHeader><CardTitle>Versions</CardTitle></CardHeader><CardContent>
        {!versions.data?.length ? <p className="text-sm text-muted-foreground">The built-in default has not been changed.</p> :
          <ul className="space-y-1 text-sm">{versions.data.map((v) => <li key={v.version}>{v.version}{v.is_current && " (current)"} · {formatDateTime(v.created_at)} · {v.change_note ?? "—"}</li>)}</ul>}
      </CardContent></Card>
      <ConfirmDialog open={reset} onOpenChange={setReset} title="Reset the template?" description="Saves the built-in default as a new version. Account mappings to lines that no longer exist will be flagged." confirmLabel="Reset"
        onConfirm={async () => { await api.post(`${FR_API}/template/reset`); await qc.invalidateQueries({ queryKey: ["fr-template"] }); await qc.invalidateQueries({ queryKey: ["fr-template-versions"] }); }} />
    </div>);
}
