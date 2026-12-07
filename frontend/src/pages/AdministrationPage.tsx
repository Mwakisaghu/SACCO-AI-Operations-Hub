import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { UserPlus, Users } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { AiUsagePanel } from "@/components/ai/AiUsagePanel";
import { Can, EmptyState, ErrorState, PageHeader } from "@/components/common";
import {
  Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Dialog, DialogContent, Field, Input,
  NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR, Textarea,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useAgents } from "@/lib/agents";
import { PERM, type AgentInfo, type Member, type Organisation, type Role } from "@/lib/types";
import { formatDateTime } from "@/lib/utils";

const TIME_ZONES = ["Africa/Nairobi", "Africa/Kampala", "Africa/Dar_es_Salaam", "Africa/Kigali", "Africa/Lagos", "Africa/Johannesburg", "UTC"];

const orgSchema = z.object({
  name: z.string().trim().min(2, "Required"),
  base_currency: z.string().regex(/^[A-Z]{3}$/, "3-letter ISO code"),
  time_zone: z.string().min(1),
  contact_email: z.union([z.email("Invalid email"), z.literal("")]),
  contact_phone: z.string().max(50),
  address: z.string().max(1000),
  preparer_title: z.string().max(100),
  reviewer_title: z.string().max(100),
  report_footer: z.string().max(500),
});

function OrganisationProfile() {
  const { can, refreshMe } = useAuth();
  const qc = useQueryClient();
  const editable = can(PERM.ORG_MANAGE);
  const org = useQuery({ queryKey: ["organisation"], queryFn: () => api.get<Organisation>("/api/v1/organisation") });
  const [msg, setMsg] = useState<{ tone: "success" | "danger"; text: string } | null>(null);
  const form = useForm<z.infer<typeof orgSchema>>({ resolver: zodResolver(orgSchema), values: org.data ? {
    name: org.data.name, base_currency: org.data.base_currency, time_zone: org.data.time_zone,
    contact_email: org.data.contact_email ?? "", contact_phone: org.data.contact_phone ?? "", address: org.data.address ?? "",
    preparer_title: String(org.data.reporting_config.preparer_title ?? ""), reviewer_title: String(org.data.reporting_config.reviewer_title ?? ""),
    report_footer: String(org.data.reporting_config.report_footer ?? ""),
  } : undefined });
  const { register, handleSubmit, formState: { errors, isSubmitting } } = form;
  if (org.isLoading) return <Card><Spinner /></Card>;
  if (org.isError) return <ErrorState error={org.error} />;
  return (
    <Card>
      <CardHeader><CardTitle>Organisation profile</CardTitle><CardDescription>Identifier <span className="num font-medium">{org.data!.code}</span> · shown on every report</CardDescription></CardHeader>
      <CardContent>
        <form noValidate className="space-y-4" onSubmit={handleSubmit(async (v) => {
          setMsg(null);
          try {
            await api.patch("/api/v1/organisation", {
              name: v.name, base_currency: v.base_currency, time_zone: v.time_zone, contact_email: v.contact_email || null,
              contact_phone: v.contact_phone || null, address: v.address || null,
              reporting_config: { ...org.data!.reporting_config, preparer_title: v.preparer_title, reviewer_title: v.reviewer_title, report_footer: v.report_footer },
            });
            await qc.invalidateQueries({ queryKey: ["organisation"] });
            await refreshMe();
            setMsg({ tone: "success", text: "Organisation updated." });
          } catch (e) { setMsg({ tone: "danger", text: e instanceof ApiError ? e.message : "Save failed" }); }
        })}>
          {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
          <fieldset disabled={!editable} className="grid gap-4 sm:grid-cols-2">
            <Field label="Organisation name" htmlFor="oname" error={errors.name?.message}><Input id="oname" {...register("name")} /></Field>
            <Field label="Base currency" htmlFor="ocur" error={errors.base_currency?.message}>
              <Input id="ocur" maxLength={3} {...register("base_currency", { setValueAs: (v: string) => v.toUpperCase() })} />
            </Field>
            <Field label="Time zone" htmlFor="otz"><NativeSelect id="otz" {...register("time_zone")}>{TIME_ZONES.map((t) => <option key={t}>{t}</option>)}</NativeSelect></Field>
            <Field label="Contact email" htmlFor="oemail" error={errors.contact_email?.message}><Input id="oemail" type="email" {...register("contact_email")} /></Field>
            <Field label="Contact phone" htmlFor="ophone"><Input id="ophone" {...register("contact_phone")} /></Field>
            <Field label="Address" htmlFor="oaddr" className="sm:col-span-2"><Textarea id="oaddr" {...register("address")} /></Field>
            <div className="sm:col-span-2"><h3 className="text-sm font-semibold">Reporting configuration</h3></div>
            <Field label="Preparer title on reports" htmlFor="oprep"><Input id="oprep" placeholder="e.g. Finance Officer" {...register("preparer_title")} /></Field>
            <Field label="Reviewer title on reports" htmlFor="orev"><Input id="orev" placeholder="e.g. Finance Manager" {...register("reviewer_title")} /></Field>
            <Field label="Report footer" htmlFor="ofoot" className="sm:col-span-2"><Input id="ofoot" {...register("report_footer")} /></Field>
          </fieldset>
          {editable && <div className="flex justify-end"><Button type="submit" loading={isSubmitting}>Save organisation</Button></div>}
        </form>
      </CardContent>
    </Card>
  );
}

const addUserSchema = z.object({
  full_name: z.string().trim().min(2, "Required"),
  email: z.email("Invalid email"),
  role_code: z.string().min(1, "Choose a role"),
});

function AddUserDialog({ roles, onDone }: { roles: Role[]; onDone: () => void }) {
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<z.infer<typeof addUserSchema>>({
    resolver: zodResolver(addUserSchema), defaultValues: { role_code: "member" },
  });
  return (
    <form noValidate className="space-y-4" onSubmit={handleSubmit(async (v) => {
      setError(null);
      try { await api.post("/api/v1/users", v); await qc.invalidateQueries({ queryKey: ["users"] }); onDone(); }
      catch (e) { setError(e instanceof ApiError ? e.message : "Could not add user"); }
    })}>
      {error && <Alert tone="danger">{error}</Alert>}
      <Field label="Full name" htmlFor="ufn" error={errors.full_name?.message}><Input id="ufn" {...register("full_name")} /></Field>
      <Field label="Email" htmlFor="uem" error={errors.email?.message}><Input id="uem" type="email" {...register("email")} /></Field>
      <Field label="Role" htmlFor="urole" error={errors.role_code?.message}>
        <NativeSelect id="urole" {...register("role_code")}>{roles.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}</NativeSelect>
      </Field>
      <Alert tone="info">New users receive a link to set their own password. Existing accounts are simply added to this organisation.</Alert>
      <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={onDone}>Cancel</Button><Button type="submit" loading={isSubmitting}>Add user</Button></div>
    </form>
  );
}

function UsersPanel() {
  const { can, user } = useAuth();
  const qc = useQueryClient();
  const manage = can(PERM.USER_MANAGE);
  const [adding, setAdding] = useState(false);
  const [notice, setNotice] = useState<{ tone: "success" | "danger"; text: string } | null>(null);
  const users = useQuery({ queryKey: ["users"], queryFn: () => api.get<Member[]>("/api/v1/users") });
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api.get<Role[]>("/api/v1/roles") });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) => api.patch(`/api/v1/users/${id}`, body),
    onSuccess: () => { setNotice({ tone: "success", text: "User updated." }); qc.invalidateQueries({ queryKey: ["users"] }); },
    onError: (e) => setNotice({ tone: "danger", text: e instanceof ApiError ? e.message : "Update failed" }),
  });
  const reset = useMutation({
    mutationFn: (id: string) => api.post(`/api/v1/users/${id}/send-password-reset`),
    onSuccess: () => setNotice({ tone: "success", text: "Password reset link sent." }),
  });
  return (
    <Card>
      <div className="flex items-center justify-between border-b border-border px-5 py-4">
        <div><h2 className="text-base font-semibold">Users and roles</h2><p className="text-sm text-muted-foreground">Members can do all operational work. Administrators can also manage users, the organisation profile, agents and settings.</p></div>
        <Can perm={PERM.USER_MANAGE}><Button size="sm" onClick={() => setAdding(true)}><UserPlus />Add user</Button></Can>
      </div>
      {notice && <div className="px-5 pt-4"><Alert tone={notice.tone}>{notice.text}</Alert></div>}
      {users.isLoading ? <Spinner /> : users.isError ? <div className="p-4"><ErrorState error={users.error} /></div>
        : !users.data?.length ? <EmptyState icon={Users} title="No users" /> : (
          <Table>
            <THead><tr><TH>User</TH><TH>Role</TH><TH>Status</TH><TH>Last sign-in</TH>{manage && <TH><span className="sr-only">Actions</span></TH>}</tr></THead>
            <TBody>{users.data.map((m) => (
              <TR key={m.user_id}>
                <TD><p className="font-medium">{m.full_name}</p><p className="text-xs text-muted-foreground">{m.email}</p></TD>
                <TD>{manage ? (
                  <NativeSelect aria-label={`Role for ${m.full_name}`} className="w-48" value={m.role_code}
                    onChange={(e) => update.mutate({ id: m.user_id, body: { role_code: e.target.value } })}>
                    {roles.data?.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
                  </NativeSelect>) : m.role_name}</TD>
                <TD>{m.is_active && m.user_is_active ? <Badge tone="success">Active</Badge> : <Badge>Inactive</Badge>}</TD>
                <TD className="text-sm text-muted-foreground">{formatDateTime(m.last_login_at)}</TD>
                {manage && <TD><div className="flex justify-end gap-1">
                  <Button variant="ghost" size="sm" onClick={() => reset.mutate(m.user_id)}>Send reset</Button>
                  {m.user_id !== user?.id && <Button variant="ghost" size="sm" onClick={() => update.mutate({ id: m.user_id, body: { is_active: !m.is_active } })}>
                    {m.is_active ? "Deactivate" : "Reactivate"}</Button>}
                </div></TD>}
              </TR>
            ))}</TBody>
          </Table>
        )}
      <Dialog open={adding} onOpenChange={setAdding}>
        {adding && <DialogContent title="Add user">{roles.data && <AddUserDialog roles={roles.data} onDone={() => setAdding(false)} />}</DialogContent>}
      </Dialog>
    </Card>
  );
}

function AgentsPanel() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const agents = useAgents();
  const [error, setError] = useState<string | null>(null);
  const toggle = useMutation({
    mutationFn: (a: AgentInfo) => api.patch<AgentInfo>(`/api/v1/agents/${a.code}`, { enabled: !a.enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["agents"] }),
    onError: (e) => setError(e instanceof ApiError ? e.message : "Update failed"),
  });
  return (
    <Card>
      <CardHeader><CardTitle>Agents</CardTitle><CardDescription>Operations enabled for this organisation. Disabling an agent hides it and blocks its API; its data is kept.</CardDescription></CardHeader>
      <CardContent className="space-y-3">
        {error && <Alert tone="danger">{error}</Alert>}
        {agents.isLoading ? <Spinner /> : agents.data?.map((a) => (
          <div key={a.code} className="flex items-center justify-between gap-4 rounded-md border border-border px-4 py-3">
            <div><p className="font-medium">{a.name} <span className="text-xs text-muted-foreground">v{a.version} · {a.category}</span></p><p className="text-sm text-muted-foreground">{a.summary}</p></div>
            <div className="flex items-center gap-3">
              {a.enabled ? <Badge tone="success">Enabled</Badge> : <Badge>Disabled</Badge>}
              {can(PERM.AGENT_MANAGE) && <Button size="sm" variant="outline" loading={toggle.isPending && toggle.variables?.code === a.code} onClick={() => toggle.mutate(a)}>{a.enabled ? "Disable" : "Enable"}</Button>}
            </div>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

export function AdministrationPage() {
  return (
    <>
      <PageHeader title="Administration" description="Organisation profile, reporting configuration, agents, users and roles." />
      <div className="space-y-6"><OrganisationProfile /><AgentsPanel /><UsersPanel />
        <Can perm={PERM.SETTINGS_MANAGE}><AiUsagePanel /></Can></div>
    </>
  );
}
