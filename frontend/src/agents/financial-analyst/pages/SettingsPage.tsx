import { useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, PlugZap, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { ErrorState, PageHeader } from "@/components/common";
import { Alert, Button, Card, CardContent, CardHeader, CardTitle, Field, Input, NativeSelect, Spinner } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import { FA_API } from "../api";
import { ConnectionChip } from "../components/shared";
import type { SettingsView } from "../types";

const SOURCE = { organisation: "Organisation key (stored encrypted)", server: "Server key (ANTHROPIC_API_KEY)", none: "No key", test: "Test provider" };

export function SettingsPage() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["fa-settings"], queryFn: () => api.get<SettingsView>(`${FA_API}/settings`) });
  const [key, setKey] = useState("");
  const [msg, setMsg] = useState<{ tone: "success" | "danger"; text: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const s = q.data!;
  const refresh = () => { qc.invalidateQueries({ queryKey: ["fa-settings"] }); qc.invalidateQueries({ queryKey: ["fa-overview"] }); };

  async function act(name: string, fn: () => Promise<unknown>, ok?: string) {
    setBusy(name); setMsg(null);
    try { await fn(); if (ok) setMsg({ tone: "success", text: ok }); refresh(); }
    catch (e) { setMsg({ tone: "danger", text: e instanceof ApiError ? e.message : "The change failed" }); }
    setBusy(null);
  }
  async function test() {
    setBusy("test"); setMsg(null);
    try { const r = await api.post<{ ok: boolean; message: string }>(`${FA_API}/settings/test`); setMsg({ tone: r.ok ? "success" : "danger", text: r.message }); refresh(); }
    catch (e) { setMsg({ tone: "danger", text: e instanceof ApiError ? e.message : "The test failed" }); }
    setBusy(null);
  }

  return (
    <div className="space-y-5">
      <PageHeader title="Financial Analyst settings" description="The Anthropic connection the analyst uses. The API key stays on the server: it is stored encrypted and never shown or sent to the browser." actions={<ConnectionChip c={s} />} />
      {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
      {!s.can_configure && <Alert tone="info">Only administrators can change these settings.</Alert>}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2 text-sm"><PlugZap className="size-4" />Connection</CardTitle></CardHeader>
          <CardContent className="space-y-4 text-sm">
            <dl className="grid grid-cols-[140px_1fr] gap-y-1.5">
              <dt className="text-muted-foreground">Status</dt><dd>{s.available ? "Available" : s.reason}</dd>
              <dt className="text-muted-foreground">API key</dt><dd>{SOURCE[s.key_source]}{s.key_hint && <span className="num ml-1">{s.key_hint}</span>}</dd>
              {s.key_set_at && <><dt className="text-muted-foreground">Key saved</dt><dd>{formatDateTime(s.key_set_at)}</dd></>}
              <dt className="text-muted-foreground">Last test</dt><dd>{s.last_test ? `${s.last_test.ok ? "Passed" : "Failed"} · ${formatDateTime(s.last_test.at)}` : "Not tested"}</dd>
            </dl>
            {s.can_configure && <>
              <label className="flex items-center gap-2"><input type="checkbox" role="switch" checked={s.enabled} disabled={!!busy}
                onChange={(e) => act("enabled", () => api.put(`${FA_API}/settings`, { enabled: e.target.checked }), e.target.checked ? "The Financial Analyst is switched on." : "The Financial Analyst is switched off.")} />
                Financial Analyst switched on for this organisation</label>
              <Field label="Claude model" htmlFor="fa-model" hint="Larger models give deeper analysis at higher cost and time.">
                <NativeSelect id="fa-model" value={s.model} disabled={!!busy} onChange={(e) => act("model", () => api.put(`${FA_API}/settings`, { model: e.target.value }), `Model set to ${e.target.value}.`)}>
                  {s.models.map((m) => <option key={m} value={m}>{m}</option>)}</NativeSelect></Field>
              <Button variant="outline" onClick={test} disabled={!!busy}><ShieldCheck className="size-4" />{busy === "test" ? "Testing…" : "Test connection"}</Button>
            </>}
          </CardContent>
        </Card>
        {s.can_configure && (
          <Card>
            <CardHeader><CardTitle className="flex items-center gap-2 text-sm"><KeyRound className="size-4" />Organisation API key</CardTitle></CardHeader>
            <CardContent className="space-y-3 text-sm">
              <p className="text-muted-foreground">Optional. Without one, the server's key is used if the server has AI switched on. Create keys at console.anthropic.com.</p>
              <form onSubmit={(e) => { e.preventDefault(); act("key", () => api.put(`${FA_API}/settings/api-key`, { api_key: key }), "The API key was saved.").then(() => setKey("")); }} className="space-y-3">
                <Field label="New API key" htmlFor="fa-key"><Input id="fa-key" type="password" autoComplete="off" spellCheck={false} value={key} onChange={(e) => setKey(e.target.value)} placeholder="sk-ant-…" /></Field>
                <div className="flex gap-2">
                  <Button type="submit" disabled={!key.trim() || !!busy}>{busy === "key" ? "Saving…" : "Save key"}</Button>
                  {s.key_source === "organisation" && <Button type="button" variant="outline" disabled={!!busy} onClick={() => act("remove", () => api.delete(`${FA_API}/settings/api-key`), "The organisation key was removed.")}>Remove key</Button>}
                </div>
              </form>
            </CardContent>
          </Card>)}
        <Card className={s.can_configure ? "lg:col-span-2" : ""}>
          <CardHeader><CardTitle className="text-sm">Usage</CardTitle></CardHeader>
          <CardContent className="grid gap-4 text-sm sm:grid-cols-3">
            <p><span className="text-muted-foreground">This month</span><br /><span className="num font-semibold">{s.usage.this_month.runs}</span> analyses · <span className="num">{(s.usage.this_month.input_tokens + s.usage.this_month.output_tokens).toLocaleString()}</span> tokens</p>
            <p><span className="text-muted-foreground">All time</span><br /><span className="num font-semibold">{s.usage.all_time.runs}</span> analyses · <span className="num">{(s.usage.all_time.input_tokens + s.usage.all_time.output_tokens).toLocaleString()}</span> tokens</p>
            <p><span className="text-muted-foreground">Organisation AI allowance</span><br /><span className="num">{s.usage.organisation_ai_this_month.tokens.toLocaleString()}</span>{s.usage.organisation_ai_this_month.limit ? ` of ${s.usage.organisation_ai_this_month.limit.toLocaleString()}` : " (no limit)"} tokens this month</p>
          </CardContent>
        </Card>
      </div>
    </div>);
}
