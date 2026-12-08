import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCheck, Download, Sparkles, Upload } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Can, ErrorState, PageHeader } from "@/components/common";
import { Alert, Badge, Button, Dialog, DialogContent, Field, Input, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { FR_API, frPath } from "../api";
import { Amount, Kpi, Tabs } from "../components/common";
import { FR, type AccountItem, type MappingsResponse } from "../types";

type Filter = "all" | "unmapped" | "suggested" | "low" | "mapped";
const CONF_TONE = { high: "success", medium: "warning", low: "danger" } as const;

export function filterAccounts(items: AccountItem[], f: Filter, search: string): AccountItem[] {
  const q = search.trim().toLowerCase();
  return items.filter((i) => (i.account_type ?? "posting") === "posting").filter((i) =>
    f === "all" || (f === "unmapped" && !i.current) || (f === "suggested" && i.current?.status === "suggested")
    || (f === "low" && i.current?.status === "suggested" && i.current.confidence === "low") || (f === "mapped" && i.current?.status === "confirmed"))
    .filter((i) => !q || i.account_no.toLowerCase().includes(q) || (i.name ?? "").toLowerCase().includes(q));
}

function LineSelect({ id, value, lines, onChange, disabled }: { id: string; value: string; lines: MappingsResponse["lines"]; onChange: (v: string) => void; disabled?: boolean }) {
  return (
    <NativeSelect id={id} aria-label="Report line" value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)} className="min-w-56">
      <option value="">— Not mapped —</option>
      <optgroup label="Statement of financial position">{lines.filter((l) => l.statement === "sfp").map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}</optgroup>
      <optgroup label="Statement of comprehensive income">{lines.filter((l) => l.statement === "sci").map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}</optgroup>
    </NativeSelect>);
}

function DatesDialog({ item, lines, onClose }: { item: AccountItem; lines: MappingsResponse["lines"]; onClose: () => void }) {
  const qc = useQueryClient();
  const [line, setLine] = useState(item.current?.line_code ?? "");
  const [from, setFrom] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const cur = item.current;
  const dayBefore = (iso: string) => { const d = new Date(`${iso}T00:00:00Z`); d.setUTCDate(d.getUTCDate() - 1); return d.toISOString().slice(0, 10); };
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent title={`Change ${item.account_no} from a date`} description="Earlier periods keep the current mapping; from the date you choose, the account maps to the new line. Comparative figures use the mapping in force at their own period end.">
        <div className="space-y-3 text-sm">
          <div><p className="font-medium">History</p><ul className="text-xs text-muted-foreground">{item.mappings.map((m) => <li key={m.id}>{m.line_label ?? m.line_code}: {m.effective_from ?? "always"} to {m.effective_to ?? "open-ended"} ({m.status})</li>)}</ul></div>
          <Field label="New report line" htmlFor="dl"><LineSelect id="dl" value={line} lines={lines} onChange={setLine} /></Field>
          <Field label="Effective from" htmlFor="df"><Input id="df" type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
          {error && <Alert tone="danger">{error}</Alert>}
          <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button>
            <Button disabled={!line || !from || !cur} loading={busy} onClick={async () => {
              setBusy(true); setError(null);
              try {
                await api.post(`${FR_API}/mappings`, { account_no: item.account_no, line_code: cur!.line_code, effective_from: cur!.effective_from, effective_to: dayBefore(from), mapping_id: cur!.id });
                await api.post(`${FR_API}/mappings`, { account_no: item.account_no, line_code: line, effective_from: from });
                await qc.invalidateQueries({ queryKey: ["fr-mappings"] }); onClose();
              } catch (e) { setError(e instanceof ApiError ? e.message : "Could not save"); await qc.invalidateQueries({ queryKey: ["fr-mappings"] }); } finally { setBusy(false); }
            }}>Save</Button></div>
        </div>
      </DialogContent>
    </Dialog>);
}

export function MappingPage() {
  const qc = useQueryClient();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["fr-mappings"], queryFn: () => api.get<MappingsResponse>(`${FR_API}/mappings`) });
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [msg, setMsg] = useState<{ tone: "success" | "danger" | "info"; text: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [dates, setDates] = useState<AccountItem | null>(null);
  const items = useMemo(() => filterAccounts(q.data?.items ?? [], filter, search), [q.data, filter, search]);
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const d = q.data!;
  const edit = can(FR.MAPPING_MANAGE);
  const act = async (key: string, fn: () => Promise<string>) => {
    setBusy(key); setMsg(null);
    try { setMsg({ tone: "success", text: await fn() }); } catch (e) { setMsg({ tone: "danger", text: e instanceof ApiError ? e.message : "Failed" }); }
    finally { setBusy(null); await qc.invalidateQueries({ queryKey: ["fr-mappings"] }); }
  };
  const suggested = items.filter((i) => i.current?.status === "suggested" && i.current.line_valid);
  return (
    <div className="space-y-5">
      <PageHeader title="Account mapping" description={`Map each account in the chart of accounts to a line of the reporting template (${d.template_version}). Suggestions come from rules on the account category and name; every suggestion is flagged in reports until a person confirms it.`}
        actions={<>
          <Button variant="outline" onClick={() => api.download(`${FR_API}/mappings/export.csv`, "Account_Mappings.csv")}><Download className="size-4" />Export</Button>
          <Can perm={FR.IMPORT}><Link to={frPath("/imports")}><Button variant="outline"><Upload className="size-4" />Import mappings</Button></Link></Can>
        </>} />
      <div className="grid gap-3 sm:grid-cols-4">
        <Kpi label="Posting accounts" value={d.stats.accounts} /><Kpi label="Mapped and confirmed" value={d.stats.mapped - d.stats.suggested} />
        <Kpi label="Suggested, not reviewed" value={d.stats.suggested} /><Kpi label="Not mapped" value={d.stats.unmapped} sub={d.stats.invalid ? `${d.stats.invalid} point to lines not in the template` : undefined} />
      </div>
      {!d.items.length && <Alert tone="info">No accounts yet. Import the chart of accounts (or a trial balance) in <Link className="underline" to={frPath("/imports")}>Data imports</Link>.</Alert>}
      {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
      <Can perm={FR.MAPPING_MANAGE}><div className="flex flex-wrap gap-2">
        <Button variant="outline" disabled={!d.stats.unmapped} loading={busy === "suggest"} onClick={() => act("suggest", async () => {
          const r = await api.post<{ created: number; no_suggestion: number }>(`${FR_API}/mappings/suggest`);
          return `${r.created} suggestion(s) created${r.no_suggestion ? `; ${r.no_suggestion} account(s) need mapping by hand` : ""}. Review them before relying on the statements.`;
        })}><Sparkles className="size-4" />Suggest mappings for unmapped accounts</Button>
        <Button variant="outline" disabled={!suggested.length} loading={busy === "confirm"} onClick={() => act("confirm", async () => {
          const r = await api.post<{ confirmed: number }>(`${FR_API}/mappings/confirm`, { ids: suggested.map((i) => i.current!.id) });
          return `${r.confirmed} mapping(s) confirmed.`;
        })}><CheckCheck className="size-4" />Confirm the {suggested.length} suggestion(s) shown</Button>
      </div></Can>
      <div className="flex flex-wrap items-end gap-3">
        <Tabs label="Filter" value={filter} onChange={setFilter} tabs={[["all", "All"], ["unmapped", "Not mapped"], ["suggested", "Suggested"], ["low", "Low confidence"], ["mapped", "Confirmed"]]} />
        <Field label="Search" htmlFor="ms"><Input id="ms" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Number or name" /></Field>
      </div>
      <div className="overflow-x-auto rounded-md border border-border">
        <Table>
          <THead><tr><TH>Account</TH><TH>Category</TH><TH className="text-right">Latest closing</TH><TH>Report line</TH><TH>Status</TH><TH /></tr></THead>
          <TBody>{items.map((i) => (
            <TR key={i.account_no}>
              <TD><div className="font-medium">{i.account_no} {i.name}</div>{!i.in_chart && <div className="text-xs text-warning">Not in the chart of accounts</div>}</TD>
              <TD className="text-xs">{[i.category, i.nature].filter(Boolean).join(" · ") || "—"}</TD>
              <TD className="text-right"><Amount v={i.latest_closing} /></TD>
              <TD><LineSelect id={`l-${i.account_no}`} value={i.current?.line_code ?? ""} lines={d.lines} disabled={!edit || busy === i.account_no}
                onChange={(v) => v && act(i.account_no, async () => {
                  await api.post(`${FR_API}/mappings`, { account_no: i.account_no, line_code: v, effective_from: i.current?.effective_from ?? null,
                    effective_to: i.current?.effective_to ?? null, mapping_id: i.current?.id ?? null });
                  return `${i.account_no} mapped to ${d.lines.find((l) => l.code === v)?.label}.`;
                })} />
                {i.current?.reason && i.current.status === "suggested" && <p className="mt-1 text-xs text-muted-foreground">{i.current.reason}</p>}
                {i.current && (i.current.effective_from || i.current.effective_to) && <p className="mt-1 text-xs text-muted-foreground">Effective {i.current.effective_from ?? "always"} to {i.current.effective_to ?? "open-ended"}</p>}
              </TD>
              <TD>{!i.current ? <Badge tone="danger">Not mapped</Badge> : i.current.status === "confirmed" ? <Badge tone="success">Confirmed</Badge>
                : <Badge tone={CONF_TONE[i.current.confidence ?? "low"]}>Suggested · {i.current.confidence}</Badge>}
                {i.current && !i.current.line_valid && <Badge tone="danger">Line not in template</Badge>}</TD>
              <TD className="whitespace-nowrap">{edit && i.current && <>
                {i.current.status === "suggested" && <Button size="sm" variant="ghost" onClick={() => act(i.account_no, async () => { await api.post(`${FR_API}/mappings/confirm`, { ids: [i.current!.id] }); return `${i.account_no} confirmed.`; })}>Confirm</Button>}
                <Button size="sm" variant="ghost" onClick={() => setDates(i)}>Change from a date</Button>
                <Button size="sm" variant="ghost" onClick={() => act(i.account_no, async () => { await api.delete(`${FR_API}/mappings/${i.current!.id}`); return `Mapping of ${i.account_no} removed.`; })}>Remove</Button>
              </>}</TD>
            </TR>))}</TBody>
        </Table>
      </div>
      {dates && <DatesDialog item={dates} lines={d.lines} onClose={() => setDates(null)} />}
    </div>);
}
