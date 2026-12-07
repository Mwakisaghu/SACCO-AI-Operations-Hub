import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ErrorState, PageHeader } from "@/components/common";
import { Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, NativeSelect, Spinner } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PERM, type SettingsMap } from "@/lib/types";
import { newPasswordSchema } from "./auth";

const LABELS: Record<string, string> = {
  "bank_reconciliation.matching.date_tolerance_days": "Date tolerance (days)",
  "bank_reconciliation.matching.amount_tolerance": "Amount tolerance",
  "bank_reconciliation.matching.description_similarity_threshold": "Description similarity threshold (0–1)",
  "bank_reconciliation.matching.max_group_size": "Maximum group-match size",
  "bank_reconciliation.reconciliation.balance_precision": "Balance agreement precision",
  "bank_reconciliation.import.running_balance_tolerance": "Running balance tolerance on import",
  "bank_reconciliation.matching.reference_date_window_days": "Reference match window (days)",
  "bank_reconciliation.matching.group_date_window_days": "Group match window (days)",
  "bank_reconciliation.matching.reference_similarity_threshold": "Reference similarity threshold (0–1)",
  "bank_reconciliation.matching.auto_confirm_exact": "Confirm exact matches automatically",
  "bank_reconciliation.classification.deposit_in_transit_days": "Deposit-in-transit window (days)",
  "bank_reconciliation.classification.long_outstanding_days": "Long-outstanding after (days)",
  "retention.source_files_days": "Source file retention (days)",
  "ai.enabled": "AI assistance for this organisation",
  "ai.monthly_token_limit": "Monthly AI token limit (0 = no limit)",
};
const GROUPS: { prefix: string; title: string; description: string }[] = [
  { prefix: "bank_reconciliation.", title: "Bank Reconciliation", description: "Matching tolerances and precision used by the deterministic matching engine." },
  { prefix: "", title: "Platform", description: "Settings shared by every agent." },
];

function SettingRow({ k, value, overridden, description, editable, kind }: { k: string; value: unknown; overridden: boolean; description: string | null; editable: boolean; kind: "int" | "decimal" | "bool" }) {
  const qc = useQueryClient();
  const meta = { label: LABELS[k] ?? k, kind };
  const [draft, setDraft] = useState(String(value));
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const dirty = draft !== String(value);
  return (
    <div className="grid gap-3 border-b border-border py-4 last:border-0 md:grid-cols-[1fr_160px_1fr_auto] md:items-end">
      <div><p className="text-sm font-medium">{meta.label} {overridden && <Badge tone="info" className="ml-1">Organisation override</Badge>}</p><p className="text-xs text-muted-foreground">{description}</p></div>
      {meta.kind === "bool"
        ? <NativeSelect aria-label={meta.label} value={draft} disabled={!editable} onChange={(e) => setDraft(e.target.value)}>
            <option value="true">On</option><option value="false">Off</option>
          </NativeSelect>
        : <Input aria-label={meta.label} className="num" value={draft} disabled={!editable} onChange={(e) => setDraft(e.target.value)} />}
      {editable ? <Input aria-label={`Reason for changing ${meta.label}`} placeholder="Reason for change" value={reason} onChange={(e) => setReason(e.target.value)} /> : <span />}
      {editable && <Button size="sm" disabled={!dirty} loading={busy} onClick={async () => {
        setErr(null); setBusy(true);
        try {
          const v = meta.kind === "int" ? Number.parseInt(draft, 10) : meta.kind === "bool" ? draft === "true" : draft.trim();
          if (meta.kind === "int" && (!/^\d+$/.test(draft.trim()))) throw new ApiError(422, "validation_failed", "Enter a whole number");
          await api.put("/api/v1/settings", { key: k, value: v, reason: reason || null });
          setReason("");
          await qc.invalidateQueries({ queryKey: ["settings"] });
        } catch (e) { setErr(e instanceof ApiError ? e.message : "Save failed"); } finally { setBusy(false); }
      }}>Save</Button>}
      {err && <p className="text-xs text-destructive md:col-span-4" role="alert">{err}</p>}
    </div>
  );
}

function ChangePassword() {
  const [msg, setMsg] = useState<{ tone: "success" | "danger"; text: string } | null>(null);
  const schema = z.object({ current_password: z.string().min(1, "Required") }).and(newPasswordSchema);
  const { register, handleSubmit, reset, formState: { errors, isSubmitting } } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  return (
    <Card>
      <CardHeader><CardTitle>Change password</CardTitle><CardDescription>Changing your password signs out all your other sessions.</CardDescription></CardHeader>
      <CardContent>
        <form noValidate className="grid max-w-md gap-4" onSubmit={handleSubmit(async (v) => {
          setMsg(null);
          try { await api.post("/api/v1/auth/password/change", { current_password: v.current_password, new_password: v.new_password }); reset(); setMsg({ tone: "success", text: "Password changed. Please sign in again on other devices." }); }
          catch (e) { setMsg({ tone: "danger", text: e instanceof ApiError ? e.message : "Change failed" }); }
        })}>
          {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
          <Field label="Current password" htmlFor="cur" error={errors.current_password?.message}><Input id="cur" type="password" autoComplete="current-password" {...register("current_password")} /></Field>
          <Field label="New password" htmlFor="new" error={errors.new_password?.message}><Input id="new" type="password" autoComplete="new-password" {...register("new_password")} /></Field>
          <Field label="Confirm new password" htmlFor="conf" error={errors.confirm?.message}><Input id="conf" type="password" autoComplete="new-password" {...register("confirm")} /></Field>
          <div><Button type="submit" loading={isSubmitting}>Change password</Button></div>
        </form>
      </CardContent>
    </Card>
  );
}

export function SettingsPage() {
  const { can } = useAuth();
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get<SettingsMap>("/api/v1/settings") });
  const entries = Object.entries(settings.data ?? {});
  const groupOf = (k: string) => GROUPS.find((g) => g.prefix && k.startsWith(g.prefix))?.prefix ?? "";
  return (
    <>
      <PageHeader title="Settings" description="Agent and platform settings, and your account security. Changes apply to future runs; each run records the configuration it used." />
      <div className="space-y-6">
        {settings.isLoading ? <Card><Spinner /></Card> : settings.isError ? <ErrorState error={settings.error} /> : GROUPS.map((g) => {
          const items = entries.filter(([k]) => groupOf(k) === g.prefix);
          if (!items.length) return null;
          return (
            <Card key={g.title}>
              <CardHeader><CardTitle>{g.title}</CardTitle>
                <CardDescription>{g.description} {can(PERM.SETTINGS_MANAGE) ? "" : "Only administrators can change these values."}</CardDescription></CardHeader>
              <CardContent className="py-0">
                {items.map(([k, st]) => <SettingRow key={`${k}-${String(st.value)}`} k={k} value={st.value} overridden={st.overridden} description={st.description}
                  editable={can(PERM.SETTINGS_MANAGE)} kind={st.kind} />)}
              </CardContent>
            </Card>
          );
        })}
        <ChangePassword />
      </div>
    </>
  );
}
