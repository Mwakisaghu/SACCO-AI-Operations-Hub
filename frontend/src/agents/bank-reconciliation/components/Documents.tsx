import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Paperclip, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { Can, ConfirmDialog } from "@/components/common";
import { Alert, Button, Input, Spinner } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { BR, type SupportingDoc } from "@/lib/types";
import { formatDateTime } from "@/lib/utils";
import { BR_API } from "../api";

const ACCEPT = ".pdf,.png,.jpg,.jpeg,.xlsx,.docx,.csv,.txt";

function size(n: number) {
  return n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1)} MB`;
}

/** Evidence attached to an exception's transaction or to an adjustment. Files are never opened in the browser
 *  from the server; they download as attachments. */
export function DocumentsPanel({ recId, exceptionId, adjustmentId, editable, compact }: {
  recId: string; exceptionId?: string; adjustmentId?: string; editable: boolean; compact?: boolean;
}) {
  const qc = useQueryClient();
  const params = new URLSearchParams();
  if (exceptionId) params.set("exception_id", exceptionId);
  if (adjustmentId) params.set("adjustment_id", adjustmentId);
  const key = ["documents", recId, exceptionId ?? "", adjustmentId ?? ""];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<SupportingDoc[]>(`${BR_API}/reconciliations/${recId}/documents?${params}`) });
  const fileRef = useRef<HTMLInputElement>(null);
  const [desc, setDesc] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<SupportingDoc | null>(null);
  const refresh = () => Promise.all([qc.invalidateQueries({ queryKey: ["documents", recId] }),
    qc.invalidateQueries({ queryKey: ["adjustments", recId] }), qc.invalidateQueries({ queryKey: ["calculation", recId] })]);

  const upload = async (file: File) => {
    setBusy(true); setError(null);
    const form = new FormData();
    form.append("file", file);
    if (desc.trim()) form.append("description", desc.trim());
    if (exceptionId) form.append("exception_id", exceptionId);
    if (adjustmentId) form.append("adjustment_id", adjustmentId);
    try { await api.upload(`${BR_API}/reconciliations/${recId}/documents`, form); setDesc(""); await refresh(); }
    catch (e) { setError(e instanceof ApiError ? e.message : "Upload failed"); }
    finally { setBusy(false); if (fileRef.current) fileRef.current.value = ""; }
  };

  return (
    <div className="space-y-2 text-sm">
      {!compact && <h3 className="inline-flex items-center gap-1 font-medium"><Paperclip className="h-4 w-4" />Supporting documents</h3>}
      {q.isLoading ? <Spinner /> : q.data?.length ? (
        <ul className="space-y-1">
          {q.data.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center gap-2 rounded bg-muted/40 px-2 py-1">
              <button type="button" className="inline-flex items-center gap-1 text-primary hover:underline"
                onClick={() => void api.download(`${BR_API}/reconciliations/${recId}/documents/${d.id}/download`, d.file_name)}>
                <Download className="h-3.5 w-3.5" />{d.file_name}</button>
              <span className="text-xs text-muted-foreground">{size(d.size_bytes)} · {d.uploaded_by ?? "Unknown"} · {formatDateTime(d.uploaded_at)}</span>
              {d.description && <span className="w-full text-xs">{d.description}</span>}
              {editable && <Can perm={BR.EXCEPTION_MANAGE}>
                <button type="button" aria-label={`Remove ${d.file_name}`} className="ml-auto text-muted-foreground hover:text-destructive"
                  onClick={() => setRemoving(d)}><Trash2 className="h-3.5 w-3.5" /></button></Can>}
            </li>))}
        </ul>
      ) : <p className="text-xs text-muted-foreground">No documents attached.</p>}
      {error && <Alert tone="danger">{error}</Alert>}
      {editable && (
        <Can perm={BR.EXCEPTION_MANAGE}>
          <div className="flex flex-wrap items-center gap-2">
            <Input aria-label="Document description" placeholder="What is it? (optional)" value={desc}
              onChange={(e) => setDesc(e.target.value)} className="max-w-xs" />
            <input ref={fileRef} type="file" accept={ACCEPT} className="hidden" aria-label="Choose a document"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); }} />
            <Button size="sm" variant="outline" loading={busy} onClick={() => fileRef.current?.click()}>
              <Paperclip className="h-3.5 w-3.5" />Attach file…</Button>
            <span className="text-xs text-muted-foreground">PDF, image, Excel, Word, CSV or text</span>
          </div>
        </Can>
      )}
      <ConfirmDialog open={removing !== null} onOpenChange={(o) => { if (!o) setRemoving(null); }} requireReason destructive
        title="Remove document" description={`Remove "${removing?.file_name}"? It stays in the audit trail but is no longer used as evidence.`}
        confirmLabel="Remove" onConfirm={async (reason) => {
          await api.post(`${BR_API}/reconciliations/${recId}/documents/${removing!.id}/remove`, { reason });
          await refresh();
        }} />
    </div>
  );
}
