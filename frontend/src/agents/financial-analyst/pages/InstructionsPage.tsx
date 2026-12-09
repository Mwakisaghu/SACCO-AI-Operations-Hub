import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, CheckCircle2, FilePlus2, History, RotateCcw, Save, Trash2, Wand2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ConfirmDialog, ErrorState, PageHeader } from "@/components/common";
import { Alert, Badge, Button, Dialog, DialogContent, Field, Input, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { cn, formatDateTime } from "@/lib/utils";
import { FA_API } from "../api";
import { Tabs } from "../components/shared";
import type { CheckResult, InstructionDoc, InstructionFile, InstructionList, InstructionVersion, SelectionPreview } from "../types";

const I = `${FA_API}/instructions`;
const msg = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);
type View = "edit" | "compare" | "history" | "try";

/** Line diff (longest common subsequence). Files are small (a few hundred lines). */
export function lineDiff(a: string, b: string): { kind: "same" | "add" | "del"; text: string }[] {
  const x = a.split("\n"), y = b.split("\n");
  const n = x.length, m = y.length;
  const L: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out: { kind: "same" | "add" | "del"; text: string }[] = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (x[i] === y[j]) { out.push({ kind: "same", text: x[i] }); i++; j++; }
    else if (L[i + 1][j] >= L[i][j + 1]) out.push({ kind: "del", text: x[i++] });
    else out.push({ kind: "add", text: y[j++] });
  }
  while (i < n) out.push({ kind: "del", text: x[i++] });
  while (j < m) out.push({ kind: "add", text: y[j++] });
  return out;
}

function Diff({ before, after }: { before: string; after: string }) {
  const lines = useMemo(() => lineDiff(before, after), [before, after]);
  const changed = lines.filter((l) => l.kind !== "same").length;
  if (!changed) return <p className="text-sm text-muted-foreground">No differences.</p>;
  // Show changed lines with two lines of context around them.
  const keep = lines.map((_, i) => lines.slice(Math.max(0, i - 2), i + 3).some((x) => x.kind !== "same"));
  return (
    <div className="max-h-[560px] overflow-auto rounded-md border border-border font-mono text-xs" aria-label="Differences">
      {lines.map((l, i) => keep[i] ? (
        <div key={i} className={cn("whitespace-pre-wrap px-3 py-0.5", l.kind === "add" && "bg-success-bg text-success", l.kind === "del" && "bg-red-50 text-destructive line-through decoration-destructive/40")}>
          <span className="mr-2 select-none text-muted-foreground">{l.kind === "add" ? "+" : l.kind === "del" ? "−" : " "}</span>{l.text || " "}</div>
      ) : keep[i - 1] ? <div key={i} className="border-y border-border bg-muted/50 px-3 py-0.5 text-muted-foreground">…</div> : null)}
    </div>);
}

export function InstructionsPage() {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const list = useQuery({ queryKey: ["fa-instructions"], queryFn: () => api.get<InstructionList>(I) });
  const key = params.get("key") ?? "instructions";
  const [dirty, setDirty] = useState(false);
  const [creating, setCreating] = useState(false);

  function open(k: string) {
    if (dirty && !window.confirm("You have unsaved changes. Leave this file without saving?")) return;
    setDirty(false);
    setParams({ key: k });
  }
  useEffect(() => {
    if (!dirty) return;
    const h = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [dirty]);

  if (list.isLoading) return <Spinner />;
  if (list.isError) return <ErrorState error={list.error} />;
  const l = list.data!;
  const file = l.files.find((f) => f.key === key) ?? l.files[0];
  return (
    <div className="space-y-5">
      <PageHeader title="Instructions and skills" description="What the analyst is told before every analysis. Edits apply to your organisation from the next analysis; the built-in versions stay available and every change is kept in the history."
        actions={l.can_edit && <Button variant="outline" onClick={() => setCreating(true)}><FilePlus2 className="size-4" />New skill</Button>} />
      {!l.can_edit && <Alert tone="info">You can read these files. Only administrators can change them.</Alert>}
      {l.problems.map((p) => <Alert key={p} tone="warning" title="A saved edit could not be used">{p}</Alert>)}
      <div className="grid gap-5 lg:grid-cols-[280px_minmax(0,1fr)]">
        <nav aria-label="Files" className="space-y-1">
          {l.files.map((f) => (
            <button key={f.key} type="button" onClick={() => open(f.key)} aria-current={f.key === file.key ? "page" : undefined}
              className={cn("w-full rounded-md border px-3 py-2 text-left text-sm", f.key === file.key ? "border-primary bg-accent" : "border-transparent hover:bg-muted")}>
              <span className="flex items-center gap-2 font-medium">{f.kind === "instructions" && <BookOpen className="size-4 text-primary" aria-hidden />}{f.title}</span>
              <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                {f.source === "organisation" ? <Badge tone="info">Customised · v{f.version}</Badge> : <Badge>Built-in</Badge>}
                {!f.builtin && <Badge tone="success">Your skill</Badge>}
                {f.quick_action && <span>quick action: {f.quick_action}</span>}
              </span>
            </button>))}
        </nav>
        <FileEditor key={file.key} file={file} canEdit={l.can_edit} quickActions={l.quick_actions} onDirty={setDirty}
          onChanged={() => { setDirty(false); qc.invalidateQueries({ queryKey: ["fa-instructions"] }); qc.invalidateQueries({ queryKey: ["fa-overview"] }); }}
          onRemoved={() => { setDirty(false); qc.invalidateQueries({ queryKey: ["fa-instructions"] }); setParams({ key: "instructions" }); }} />
      </div>
      {creating && <NewSkillDialog onClose={() => setCreating(false)} onCreated={(k) => { setCreating(false); qc.invalidateQueries({ queryKey: ["fa-instructions"] }); setParams({ key: k }); }} />}
    </div>);
}

function FileEditor({ file, canEdit, quickActions, onDirty, onChanged, onRemoved }: {
  file: InstructionFile; canEdit: boolean; quickActions: Record<string, string>; onDirty: (d: boolean) => void; onChanged: () => void; onRemoved: () => void;
}) {
  const doc = useQuery({ queryKey: ["fa-instruction", file.key], queryFn: () => api.get<InstructionDoc>(`${I}/file?key=${encodeURIComponent(file.key)}`) });
  const [draft, setDraft] = useState<string | null>(null);
  const [view, setView] = useState<View>("edit");
  const [check, setCheck] = useState<CheckResult | null>(null);
  const [saving, setSaving] = useState(false);
  const [confirm, setConfirm] = useState<"reset" | "remove" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  useEffect(() => { if (doc.data) { setDraft(doc.data.content); setCheck(null); } }, [doc.data]);
  if (doc.isLoading || draft == null) return <Spinner />;
  if (doc.isError) return <ErrorState error={doc.error} />;
  const d = doc.data!;
  const changed = draft !== d.content;

  function edit(v: string) { setDraft(v); setCheck(null); setDone(null); onDirty(v !== d.content); }
  async function runCheck() {
    setError(null);
    try { const r = await api.post<CheckResult>(`${I}/check`, { key: file.key, content: draft }); setCheck(r); return r; }
    catch (e) { setError(msg(e, "The check failed")); return null; }
  }
  async function save(note: string) {
    setSaving(true); setError(null);
    try {
      await api.put(`${I}/file`, { key: file.key, content: draft, note, base_version: d.version });
      setDone("Saved. The next analysis uses this version."); onChanged(); await doc.refetch();
    } catch (e) { setError(msg(e, "The file was not saved")); }
    setSaving(false);
  }
  async function act(kind: "reset" | "remove", note: string) {
    setError(null);
    try {
      await api.post(`${I}/${kind}`, { key: file.key, note: note || undefined });
      if (kind === "remove") onRemoved(); else { setDone("Reset to the built-in version."); onChanged(); await doc.refetch(); }
    } catch (e) { setError(msg(e, "The change failed")); }
  }

  return (
    <section className="min-w-0 space-y-4 rounded-lg border border-border bg-card p-5">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">{d.title}</h2>
          <p className="text-xs text-muted-foreground">
            {d.source === "organisation" ? `Customised version ${d.version}${file.updated_by ? ` by ${file.updated_by}` : ""}${file.updated_at ? ` · ${formatDateTime(file.updated_at)}` : ""}` : "Built-in version (as shipped)"}
            <span className="ml-2 font-mono">sha256 {d.sha256.slice(0, 12)}…</span></p>
        </div>
        {canEdit && <div className="flex flex-wrap gap-2">
          {d.source === "organisation" && file.builtin && <Button size="sm" variant="outline" onClick={() => setConfirm("reset")}><RotateCcw className="size-4" />Reset to built-in</Button>}
          {!file.builtin && <Button size="sm" variant="ghost" onClick={() => setConfirm("remove")}><Trash2 className="size-4" />Remove skill</Button>}
        </div>}
      </header>
      <Tabs value={view} onChange={setView} label="File views" tabs={[["edit", canEdit ? "Edit" : "View"], ["compare", "Compare with built-in"], ["history", "History"], ["try", "Try selection"]]} />
      {error && <Alert tone="danger">{error}</Alert>}
      {done && <Alert tone="success">{done}</Alert>}

      {view === "edit" && <>
        <Textarea aria-label={`Content of ${d.title}`} value={draft} onChange={(e) => edit(e.target.value)} readOnly={!canEdit} spellCheck={false}
          className="min-h-[520px] font-mono text-xs leading-relaxed" />
        {check && <CheckPanel r={check} quickActions={quickActions} />}
        {canEdit && <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-muted-foreground">{file.kind === "skill" ? "The header between the --- lines controls when the skill is used and what results it must produce. " : ""}Every save is checked first: a change that would stop analyses from working is refused.</p>
          <div className="flex gap-2">
            {changed && <Button variant="ghost" onClick={() => edit(d.content)}>Discard changes</Button>}
            <Button variant="outline" onClick={runCheck}><CheckCircle2 className="size-4" />Check</Button>
            <SaveButton disabled={!changed || saving} onSave={save} onBeforeOpen={runCheck} />
          </div>
        </div>}
      </>}
      {view === "compare" && (d.builtin_content == null
        ? <p className="text-sm text-muted-foreground">This skill was created by your organisation; there is no built-in version.</p>
        : <><p className="text-xs text-muted-foreground">Built-in version compared with {changed ? "your unsaved draft" : "the version in use"}.</p><Diff before={d.builtin_content} after={draft} /></>)}
      {view === "history" && <HistoryView file={file} canEdit={canEdit} onRestored={async () => { onChanged(); await doc.refetch(); setView("edit"); setDone("Version restored."); }} />}
      {view === "try" && <TryView fileKey={file.key} draft={changed ? draft : null} quickActions={quickActions} />}
      <ConfirmDialog open={confirm === "reset"} onOpenChange={(v) => !v && setConfirm(null)} title="Reset to the built-in version?" confirmLabel="Reset" requireReason
        description="Your customised versions stay in the history and can be restored." onConfirm={async (reason?: string) => { await act("reset", (reason ?? "").slice(0, 300)); setConfirm(null); }} />
      <ConfirmDialog open={confirm === "remove"} onOpenChange={(v) => !v && setConfirm(null)} title="Remove this skill?" destructive confirmLabel="Remove" requireReason
        description="It will no longer be used. Its versions stay in the history." onConfirm={async (reason?: string) => { await act("remove", (reason ?? "").slice(0, 300)); setConfirm(null); }} />
    </section>);
}

function CheckPanel({ r, quickActions }: { r: CheckResult; quickActions: Record<string, string> }) {
  return (
    <div className="space-y-2" aria-label="Check result">
      {r.ok ? <Alert tone="success" title="Ready to save">No problems found{r.warnings.length ? "; see the notes below" : ""}.</Alert>
        : <Alert tone="danger" title="This cannot be saved yet"><ul className="list-disc pl-5">{r.errors.map((e) => <li key={e}>{e}</li>)}</ul></Alert>}
      {r.warnings.length > 0 && <Alert tone="warning" title="Notes"><ul className="list-disc pl-5">{r.warnings.map((w) => <li key={w}>{w}</li>)}</ul></Alert>}
      {r.parsed && (
        <dl className="grid grid-cols-[130px_1fr] gap-y-1 rounded-md border border-border p-3 text-xs">
          <dt className="text-muted-foreground">Quick action</dt><dd>{r.parsed.quick_action ? `${r.parsed.quick_action} (${quickActions[r.parsed.quick_action] ?? ""})` : "None"}</dd>
          <dt className="text-muted-foreground">Keywords</dt><dd className="flex flex-wrap gap-1">{r.parsed.keywords.length ? r.parsed.keywords.map((k) => <Badge key={k}>{k}</Badge>) : "None"}</dd>
          <dt className="text-muted-foreground">Also loads</dt><dd>{r.parsed.includes.join(", ") || "Nothing"}</dd>
          <dt className="text-muted-foreground">Needs data</dt><dd>{r.parsed.required_data.join(", ") || "Nothing specific"}</dd>
          <dt className="text-muted-foreground">Must produce</dt><dd>{r.parsed.outputs.join(", ") || "Summary only"}</dd>
        </dl>)}
    </div>);
}

function SaveButton({ disabled, onSave, onBeforeOpen }: { disabled: boolean; onSave: (note: string) => Promise<void>; onBeforeOpen: () => Promise<CheckResult | null> }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  return <>
    <Button disabled={disabled} onClick={async () => { const r = await onBeforeOpen(); if (r?.ok) { setNote(""); setOpen(true); } }}><Save className="size-4" />Save</Button>
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent title="Save this version" description="Say what changed and why. The note is kept in the history and the audit trail.">
        <Field label="Change note" htmlFor="fa-note"><Input id="fa-note" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Liquidity minimum updated per SASRA circular" /></Field>
        <div className="mt-4 flex justify-end gap-2"><Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
          <Button disabled={!note.trim()} onClick={async () => { await onSave(note.trim()); setOpen(false); }}>Save version</Button></div>
      </DialogContent>
    </Dialog>
  </>;
}

function HistoryView({ file, canEdit, onRestored }: { file: InstructionFile; canEdit: boolean; onRestored: () => void }) {
  const h = useQuery({ queryKey: ["fa-instruction-history", file.key], queryFn: () => api.get<InstructionVersion[]>(`${I}/history?key=${encodeURIComponent(file.key)}`) });
  const [viewing, setViewing] = useState<{ version: number; content: string } | null>(null);
  const [restoring, setRestoring] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (h.isLoading) return <Spinner />;
  if (!h.data?.length) return <p className="text-sm text-muted-foreground">No changes yet: the built-in version has always been used.</p>;
  const ACTION = { edit: "Edited", restore: "Restored", reset: "Reset to built-in", create: "Created", delete: "Removed" };
  return (
    <div className="space-y-3">
      {error && <Alert tone="danger">{error}</Alert>}
      <Table><THead><TR><TH>Version</TH><TH>Change</TH><TH>Note</TH><TH>By</TH><TH>When</TH><TH><span className="sr-only">Actions</span></TH></TR></THead>
        <TBody>{h.data.map((v, i) => (
          <TR key={v.version}><TD className="num">v{v.version}{i === 0 && <Badge tone="info" className="ml-1">in use</Badge>}</TD><TD>{ACTION[v.action]}</TD>
            <TD className="max-w-xs text-sm">{v.note}</TD><TD className="text-sm">{v.created_by ?? "—"}</TD><TD className="whitespace-nowrap text-sm">{formatDateTime(v.created_at)}</TD>
            <TD className="whitespace-nowrap text-right">
              <Button size="sm" variant="ghost" onClick={async () => { const r = await api.get<{ content: string }>(`${I}/version?key=${encodeURIComponent(file.key)}&version=${v.version}`); setViewing({ version: v.version, content: r.content }); }}><History className="size-4" />View</Button>
              {canEdit && i > 0 && v.action !== "delete" && <Button size="sm" variant="ghost" onClick={() => setRestoring(v.version)}><RotateCcw className="size-4" />Restore</Button>}
            </TD></TR>))}</TBody></Table>
      {viewing && <Dialog open onOpenChange={(o) => !o && setViewing(null)}>
        <DialogContent title={`${file.title}: version ${viewing.version}`} className="max-w-4xl">
          <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap rounded-md border border-border bg-muted/40 p-3 font-mono text-xs">{viewing.content}</pre>
        </DialogContent></Dialog>}
      <ConfirmDialog open={restoring != null} onOpenChange={(o) => !o && setRestoring(null)} title={`Restore version ${restoring}?`} confirmLabel="Restore"
        description="A new version is created with that content; nothing is deleted." onConfirm={async () => {
          try { await api.post(`${I}/restore`, { key: file.key, version: restoring }); setRestoring(null); h.refetch(); onRestored(); }
          catch (e) { setError(msg(e, "The version could not be restored")); setRestoring(null); }
        }} />
    </div>);
}

function TryView({ fileKey, draft, quickActions }: { fileKey: string; draft: string | null; quickActions: Record<string, string> }) {
  const [request, setRequest] = useState("");
  const [quick, setQuick] = useState("");
  const [useDraft, setUseDraft] = useState(true);
  const [result, setResult] = useState<SelectionPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function run() {
    setError(null);
    try {
      setResult(await api.post<SelectionPreview>(`${I}/preview`, { request, quick_action: quick || null,
        ...(draft != null && useDraft ? { draft_key: fileKey, draft } : {}) }));
    } catch (e) { setError(msg(e, "The preview failed")); }
  }
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">See which skills a request would load, without calling Claude.</p>
      <div className="grid gap-3 sm:grid-cols-[1fr_220px_auto] sm:items-end">
        <Field label="Request" htmlFor="fa-try"><Input id="fa-try" value={request} onChange={(e) => setRequest(e.target.value)} placeholder="e.g. What dividend can we afford this year?" /></Field>
        <Field label="Quick action" htmlFor="fa-try-qa"><NativeSelect id="fa-try-qa" value={quick} onChange={(e) => setQuick(e.target.value)}>
          <option value="">None</option>{Object.entries(quickActions).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</NativeSelect></Field>
        <Button onClick={run} disabled={!request.trim() && !quick}><Wand2 className="size-4" />Try</Button>
      </div>
      {draft != null && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={useDraft} onChange={(e) => setUseDraft(e.target.checked)} />Use my unsaved changes to this file</label>}
      {error && <Alert tone="danger">{error}</Alert>}
      {result && (
        <div className="rounded-md border border-border p-4 text-sm" aria-label="Selection result">
          <p className="font-medium">Skills loaded: {result.skills.map((s) => s.title).join(", ")}</p>
          <p className="text-xs text-muted-foreground">Because: {result.reason}</p>
          <dl className="mt-3 grid grid-cols-[150px_1fr] gap-y-1 text-xs">
            <dt className="text-muted-foreground">Data the skills need</dt><dd>{result.required_data.join(", ") || "—"}</dd>
            <dt className="text-muted-foreground">Results they must produce</dt><dd>{result.required_outputs.join(", ") || "Summary only"}</dd>
            <dt className="text-muted-foreground">Instructions size</dt><dd className="num">{result.prompt_characters.toLocaleString()} characters</dd>
          </dl>
          {result.problems.map((p) => <p key={p} className="mt-2 text-xs text-warning">{p}</p>)}
        </div>)}
    </div>);
}

function NewSkillDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (key: string) => void }) {
  const [title, setTitle] = useState("");
  const [name, setName] = useState("");
  const [touched, setTouched] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const slug = touched ? name : title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
  async function create() {
    setError(null);
    try { const r = await api.post<InstructionDoc>(`${I}/skills`, { name: slug, title }); onCreated(r.key); }
    catch (e) { setError(msg(e, "The skill could not be created")); }
  }
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title="New skill" description="Starts from a template you then edit: header (when it is used, what it must produce) and procedure.">
        <div className="space-y-3">
          <Field label="Title" htmlFor="ns-title"><Input id="ns-title" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder="Dividend capacity analysis" /></Field>
          <Field label="Name (folder)" htmlFor="ns-name" hint="Lower-case letters, digits and hyphens; cannot be changed later.">
            <Input id="ns-name" value={slug} onChange={(e) => { setTouched(true); setName(e.target.value); }} /></Field>
          {error && <Alert tone="danger">{error}</Alert>}
          <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={create} disabled={slug.length < 2}>Create</Button></div>
        </div>
      </DialogContent>
    </Dialog>);
}
