import type { LucideIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useAuth } from "@/lib/auth";
import { ApiError } from "@/lib/api";
import { Alert, Button, Dialog, DialogContent, Field, Textarea } from "./ui";

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex gap-2">{actions}</div>}
    </div>
  );
}

export function EmptyState({ icon: Icon, title, children, action }: {
  icon: LucideIcon; title: string; children?: ReactNode; action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-14 text-center">
      <div className="rounded-full bg-accent p-3 text-primary"><Icon className="size-6" aria-hidden /></div>
      <p className="font-medium">{title}</p>
      {children && <div className="max-w-md text-sm text-muted-foreground">{children}</div>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}

export function ErrorState({ error }: { error: unknown }) {
  const msg = error instanceof ApiError ? error.message : "Something went wrong.";
  return <Alert tone="danger" title="Could not load data">{msg}</Alert>;
}

/** Renders children only if the current membership holds the permission. UI convenience only: the API enforces it. */
export function Can({ perm, children, fallback = null }: { perm: string; children: ReactNode; fallback?: ReactNode }) {
  const { can } = useAuth();
  return <>{can(perm) ? children : fallback}</>;
}

/** Confirmation dialog for important actions, optionally requiring a written reason. */
export function ConfirmDialog({ open, onOpenChange, title, description, confirmLabel, destructive, requireReason, onConfirm }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: string; description: string; confirmLabel: string;
  destructive?: boolean; requireReason?: boolean; onConfirm: (reason: string) => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tooShort = requireReason && reason.trim().length < 3;
  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) { setReason(""); setError(null); } onOpenChange(o); }}>
      <DialogContent title={title} description={description}>
        {requireReason && (
          <Field label="Reason (recorded in the audit trail)" htmlFor="confirm-reason">
            <Textarea id="confirm-reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000} />
          </Field>
        )}
        {error && <Alert tone="danger" className="mt-3">{error}</Alert>}
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant={destructive ? "destructive" : "default"} disabled={tooShort} loading={busy}
            onClick={async () => {
              setBusy(true); setError(null);
              try { await onConfirm(reason.trim()); setReason(""); onOpenChange(false); }
              catch (e) { setError(e instanceof ApiError ? e.message : "Action failed"); }
              finally { setBusy(false); }
            }}>{confirmLabel}</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
