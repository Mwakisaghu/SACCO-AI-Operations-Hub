import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ErrorState, PageHeader } from "@/components/common";
import { Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, Spinner } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PERM, type SettingsMap } from "@/lib/types";
import { newPasswordSchema } from "./auth";

const LABELS: Record<string, { label: string; kind: "int" | "decimal" }> = {
  "matching.date_tolerance_days": { label: "Date tolerance (days)", kind: "int" },
  "matching.amount_tolerance": { label: "Amount tolerance", kind: "decimal" },
  "matching.description_similarity_threshold": { label: "Description similarity threshold (0–1)", kind: "decimal" },
  "matching.max_group_size": { label: "Maximum group-match size", kind: "int" },
  "reconciliation.balance_precision": { label: "Balance agreement precision", kind: "decimal" },
  "retention.source_files_days": { label: "Source file retention (days)", kind: "int" },
};

function SettingRow({ k, value, overridden, description, editable }: { k: string; value: unknown; overridden: boolean; description: string | null; editable: boolean }) {
  const qc = useQueryClient();
  const meta = LABELS[k] ?? { label: k, kind: "decimal" as const };
  const [draft, setDraft] = useState(String(value));
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const dirty = draft !== String(value);
  return (
    <div className="grid gap-3 border-b border-border py-4 last:border-0 md:grid-cols-[1fr_160px_1fr_auto] md:items-end">
      <div><p className="text-sm font-medium">{meta.label} {overridden && <Badge tone="info" className="ml-1">Organisation override</Badge>}</p><p className="text-xs text-muted-foreground">{description}</p></div>
      <Input aria-label={meta.label} className="num" value={draft} disabled={!editable} onChange={(e) => setDraft(e.target.value)} />
      {editable ? <Input aria-label={`Reason for changing ${meta.label}`} placeholder="Reason for change" value={reason} onChange={(e) => setReason(e.target.value)} /> : <span />}
      {editable && <Button size="sm" disabled={!dirty} loading={busy} onClick={async () => {
        setErr(null); setBusy(true);
        try {
          const v = meta.kind === "int" ? Number.parseInt(draft, 10) : draft.trim();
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
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get<SettingsMap>("/api/v1/settings"), enabled: can(PERM.RECON_VIEW) });
  return (
    <>
      <PageHeader title="Settings" description="Matching tolerances and reconciliation precision used by the deterministic matching engine, and your account security." />
      <div className="space-y-6">
        {can(PERM.RECON_VIEW) && (
          <Card>
            <CardHeader><CardTitle>Matching and reconciliation</CardTitle>
              <CardDescription>{can(PERM.SETTINGS_MANAGE) ? "Changes apply to future reconciliation runs; each run records the configuration it used." : "Only administrators can change these values."}</CardDescription></CardHeader>
            <CardContent className="py-0">
              {settings.isLoading ? <Spinner /> : settings.isError ? <div className="py-4"><ErrorState error={settings.error} /></div> :
                Object.entries(settings.data!).map(([k, s]) => <SettingRow key={`${k}-${String(s.value)}`} k={k} value={s.value} overridden={s.overridden} description={s.description} editable={can(PERM.SETTINGS_MANAGE)} />)}
            </CardContent>
          </Card>
        )}
        <ChangePassword />
      </div>
    </>
  );
}
