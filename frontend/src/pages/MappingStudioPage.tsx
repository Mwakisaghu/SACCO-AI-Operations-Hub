import { useQuery, useQueryClient } from "@tanstack/react-query";
import { History, TableProperties } from "lucide-react";
import { useState } from "react";
import { Can, ConfirmDialog, EmptyState, ErrorState, PageHeader } from "@/components/common";
import { MappingEditor, mappingProblems } from "@/components/ingestion/MappingEditor";
import {
  Alert, Badge, Button, Card, Dialog, DialogContent, Field, Input, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PERM, type MappingConfig, type MappingProfile, type TargetSchema } from "@/lib/types";
import { formatDateTime } from "@/lib/utils";

/** Platform Mapping Studio: versioned import profiles for every agent's file types. */
export function MappingStudioPage() {
  const { can } = useAuth();
  const [schemaFilter, setSchemaFilter] = useState("");
  const [showRetired, setShowRetired] = useState(false);
  const [selected, setSelected] = useState<MappingProfile | null>(null);
  const schemas = useQuery({ queryKey: ["ingestion-schemas"], queryFn: () => api.get<TargetSchema[]>("/api/v1/ingestion/schemas") });
  const qs = new URLSearchParams({ ...(schemaFilter && { target_schema: schemaFilter }), ...(showRetired && { include_retired: "true" }) }).toString();
  const profiles = useQuery({ queryKey: ["mapping-profiles", qs], queryFn: () => api.get<MappingProfile[]>(`/api/v1/mapping-profiles${qs ? `?${qs}` : ""}`) });
  const schemaName = (code: string) => schemas.data?.find((s) => s.code === code)?.name ?? code;

  return (
    <>
      <PageHeader title="Mapping Studio"
        description="Saved column mappings for imported files. A matching profile is applied automatically when a file with the same column layout is uploaded. Editing creates a new version; earlier versions stay attached to the imports that used them." />
      <Card>
        <div className="flex flex-col gap-3 border-b border-border p-4 sm:flex-row sm:items-center">
          <NativeSelect aria-label="Filter by file type" className="sm:w-72" value={schemaFilter} onChange={(e) => setSchemaFilter(e.target.value)}>
            <option value="">All file types</option>
            {schemas.data?.map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
          </NativeSelect>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={showRetired} onChange={(e) => setShowRetired(e.target.checked)} />Show retired profiles</label>
        </div>
        {profiles.isLoading ? <Spinner /> : profiles.isError ? <div className="p-4"><ErrorState error={profiles.error} /></div>
          : !profiles.data?.length ? (
            <EmptyState icon={TableProperties} title="No mapping profiles yet">
              Profiles are created when you map a file in the Import Centre and choose “Save as a new profile”.
            </EmptyState>
          ) : (
            <Table>
              <THead><tr><TH>Profile</TH><TH>File type</TH><TH>Version</TH><TH>Columns mapped</TH><TH>Last changed</TH><TH>Status</TH></tr></THead>
              <TBody>{profiles.data.map((p) => (
                <TR key={p.id} className="cursor-pointer" onClick={() => setSelected(p)}>
                  <TD><button className="font-medium text-primary hover:underline">{p.name}</button></TD>
                  <TD className="text-sm">{schemaName(p.target_schema)}</TD>
                  <TD className="num text-sm">v{p.version}</TD>
                  <TD className="text-sm">{Object.keys(p.config.columns).length} of {p.sample_headers.length}</TD>
                  <TD className="text-sm text-muted-foreground">{formatDateTime(p.created_at)}</TD>
                  <TD>{p.retired ? <Badge>Retired</Badge> : <Badge tone="success">Active</Badge>}</TD>
                </TR>
              ))}</TBody>
            </Table>
          )}
      </Card>
      <Dialog open={!!selected} onOpenChange={(o) => !o && setSelected(null)}>
        {selected && schemas.data && (
          <DialogContent className="max-w-4xl" title={selected.name} description={`${schemaName(selected.target_schema)} · version ${selected.version}`}>
            <ProfileDetail profile={selected} schema={schemas.data.find((s) => s.code === selected.target_schema)!} canManage={can(PERM.MAPPING_MANAGE)}
              onChanged={(p) => setSelected(p)} />
          </DialogContent>
        )}
      </Dialog>
    </>
  );
}

function ProfileDetail({ profile, schema, canManage, onChanged }: {
  profile: MappingProfile; schema: TargetSchema; canManage: boolean; onChanged: (p: MappingProfile | null) => void;
}) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [cfg, setCfg] = useState<MappingConfig>(profile.config);
  const [name, setName] = useState(profile.name);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [retiring, setRetiring] = useState(false);
  const versions = useQuery({ queryKey: ["profile-versions", profile.profile_key], queryFn: () => api.get<MappingProfile[]>(`/api/v1/mapping-profiles/${profile.profile_key}/versions`) });
  const refresh = async () => {
    await qc.invalidateQueries({ queryKey: ["mapping-profiles"] });
    await qc.invalidateQueries({ queryKey: ["profile-versions", profile.profile_key] });
  };
  const fieldLabel = (f: string) => schema.fields.find((x) => x.name === f)?.label ?? f;

  if (editing) {
    const problems = mappingProblems(cfg, schema, profile.sample_headers);
    return (
      <div className="space-y-5">
        <Field label="Profile name" htmlFor="pn"><Input id="pn" value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <MappingEditor schema={schema} headers={profile.sample_headers} value={cfg} onChange={setCfg} />
        <Field label="What changed and why? (recorded in the audit trail)" htmlFor="note"><Input id="note" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        {error && <Alert tone="danger">{error}</Alert>}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => setEditing(false)}>Cancel</Button>
          <Button loading={busy} disabled={problems.length > 0 || note.trim().length < 3} onClick={async () => {
            setBusy(true); setError(null);
            try {
              const p = await api.post<MappingProfile>(`/api/v1/mapping-profiles/${profile.profile_key}/versions`, { config: cfg, name, note: note.trim() });
              await refresh(); setEditing(false); setNote(""); onChanged(p);
            } catch (e) { setError(e instanceof ApiError ? e.message : "Save failed"); } finally { setBusy(false); }
          }}>Save version {profile.version + 1}</Button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {profile.retired && <Alert tone="warning">Retired: this profile is no longer applied automatically.</Alert>}
      <div>
        <h3 className="mb-2 text-sm font-semibold">Column mapping</h3>
        <Table>
          <THead><tr><TH>Standard field</TH><TH>Source column</TH></tr></THead>
          <TBody>{Object.entries(profile.config.columns).map(([f, c]) => <TR key={f}><TD className="text-sm">{fieldLabel(f)}</TD><TD className="text-sm">{c}</TD></TR>)}</TBody>
        </Table>
        <p className="mt-2 text-xs text-muted-foreground">
          Amounts: {profile.config.amount_mode.replace(/_/g, " ")} · dates: {profile.config.date_format ?? (profile.config.day_first ? "detected, day-first" : "detected, month-first")} · decimal separator “{profile.config.decimal_separator}”
        </p>
      </div>
      <div>
        <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold"><History className="size-4" />Version history</h3>
        {versions.isLoading ? <Spinner /> : (
          <ul className="divide-y divide-border rounded-md border border-border text-sm">
            {versions.data?.map((v) => (
              <li key={v.id} className="flex items-start justify-between gap-3 px-3 py-2">
                <div><span className="font-medium">v{v.version}</span> {v.is_current && <Badge tone="info" className="ml-1">Current</Badge>}
                  <p className="text-xs text-muted-foreground">{v.change_note ?? "Created"}</p></div>
                <span className="text-xs text-muted-foreground">{formatDateTime(v.created_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <Can perm={PERM.MAPPING_MANAGE}>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => setRetiring(true)}>{profile.retired ? "Restore" : "Retire"}</Button>
          {canManage && <Button onClick={() => setEditing(true)}>Edit (new version)</Button>}
        </div>
      </Can>
      <ConfirmDialog open={retiring} onOpenChange={setRetiring} requireReason destructive={!profile.retired}
        title={profile.retired ? "Restore this profile?" : "Retire this profile?"} confirmLabel={profile.retired ? "Restore" : "Retire"}
        description={profile.retired ? "It will be applied automatically again to matching files." : "It will no longer be applied automatically. Past imports keep their link to it."}
        onConfirm={async (reason) => {
          const p = await api.post<MappingProfile>(`/api/v1/mapping-profiles/${profile.profile_key}/retire`, { retired: !profile.retired, reason });
          await refresh(); onChanged(p);
        }} />
    </div>
  );
}
