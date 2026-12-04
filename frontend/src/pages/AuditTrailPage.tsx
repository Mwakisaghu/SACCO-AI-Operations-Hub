import { useQuery } from "@tanstack/react-query";
import { ListChecks } from "lucide-react";
import { Fragment, useState } from "react";
import { EmptyState, ErrorState, PageHeader } from "@/components/common";
import { Button, Card, Input, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { api } from "@/lib/api";
import type { AuditLog } from "@/lib/types";
import { formatDateTime } from "@/lib/utils";

const PAGE = 50;
const ENTITY_TYPES = ["", "user", "organisation", "bank_account", "cashbook_account", "system_setting"];

export function AuditTrailPage() {
  const [action, setAction] = useState("");
  const [entityType, setEntityType] = useState("");
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const qs = new URLSearchParams({ limit: String(PAGE), offset: String(offset), ...(action && { action }), ...(entityType && { entity_type: entityType }) });
  const logs = useQuery({ queryKey: ["audit", qs.toString()], queryFn: () => api.get<AuditLog[]>(`/api/v1/audit-logs?${qs}`) });

  return (
    <>
      <PageHeader title="Audit Trail" description="Append-only record of sign-ins, configuration changes, uploads, reviews and approvals. Entries cannot be edited or deleted." />
      <Card>
        <div className="flex flex-col gap-3 border-b border-border p-4 sm:flex-row">
          <Input aria-label="Filter by action" placeholder="Action, e.g. bank_account.updated" value={action} onChange={(e) => { setAction(e.target.value.trim()); setOffset(0); }} />
          <NativeSelect aria-label="Filter by entity type" className="sm:w-56" value={entityType} onChange={(e) => { setEntityType(e.target.value); setOffset(0); }}>
            {ENTITY_TYPES.map((t) => <option key={t} value={t}>{t || "All entity types"}</option>)}
          </NativeSelect>
        </div>
        {logs.isLoading ? <Spinner /> : logs.isError ? <div className="p-4"><ErrorState error={logs.error} /></div>
          : !logs.data?.length ? <EmptyState icon={ListChecks} title="No audit entries match" /> : (
            <Table>
              <THead><tr><TH>When</TH><TH>User</TH><TH>Action</TH><TH>Entity</TH><TH>Reason</TH><TH><span className="sr-only">Details</span></TH></tr></THead>
              <TBody>{logs.data.map((l) => (
                <Fragment key={l.id}>
                  <TR>
                    <TD className="whitespace-nowrap text-sm">{formatDateTime(l.occurred_at)}</TD>
                    <TD className="text-sm">{l.actor_email ?? "System"}</TD>
                    <TD><code className="rounded bg-muted px-1.5 py-0.5 text-xs">{l.action}</code></TD>
                    <TD className="text-sm">{l.entity_type ?? "—"}</TD>
                    <TD className="max-w-xs truncate text-sm">{l.reason ?? "—"}</TD>
                    <TD className="text-right"><Button variant="ghost" size="sm" aria-expanded={open === l.id} onClick={() => setOpen(open === l.id ? null : l.id)}>{open === l.id ? "Hide" : "Details"}</Button></TD>
                  </TR>
                  {open === l.id && (
                    <tr><td colSpan={6} className="bg-muted/40 px-4 py-3">
                      <pre className="overflow-x-auto text-xs">{JSON.stringify({ entity_id: l.entity_id, ip: l.ip_address, ...l.details }, null, 2)}</pre>
                    </td></tr>
                  )}
                </Fragment>
              ))}</TBody>
            </Table>
          )}
        <div className="flex items-center justify-between border-t border-border px-4 py-3 text-sm">
          <span className="text-muted-foreground">Showing {offset + 1}–{offset + (logs.data?.length ?? 0)}</span>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
            <Button variant="outline" size="sm" disabled={(logs.data?.length ?? 0) < PAGE} onClick={() => setOffset(offset + PAGE)}>Next</Button>
          </div>
        </div>
      </Card>
    </>
  );
}
