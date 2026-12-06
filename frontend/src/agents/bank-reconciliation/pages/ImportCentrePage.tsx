import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileUp, Upload } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";
import { Can, EmptyState, ErrorState, PageHeader } from "@/components/common";
import {
  Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, NativeSelect, Spinner,
  Table, TBody, TD, TH, THead, TR,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { BR, type BankAccount, type BankProfile, type ImportBatch, type ImportKind, type Page } from "@/lib/types";
import { formatDateTime, formatMoney, parseMoneyInput } from "@/lib/utils";
import { BR_API, brPath } from "../api";

export const KIND_LABEL: Record<ImportKind, string> = { bank_statement: "Bank statement", cashbook: "Cashbook" };
export const STATUS_BADGE: Record<ImportBatch["status"], { tone: "neutral" | "success" | "warning" | "danger" | "info"; label: string }> = {
  uploaded: { tone: "neutral", label: "Uploaded" },
  needs_mapping: { tone: "warning", label: "Needs mapping" },
  validated: { tone: "info", label: "Validated" },
  accepted: { tone: "success", label: "Accepted" },
  discarded: { tone: "neutral", label: "Discarded" },
};

const optionalMoney = z.string().trim().refine((v) => v === "" || parseMoneyInput(v) !== null, "Enter an amount with up to 2 decimals");

export const uploadSchema = z.object({
  kind: z.enum(["bank_statement", "cashbook"]),
  bank_account_id: z.string().min(1, "Choose a bank account"),
  period_start: z.string().min(1, "Required"),
  period_end: z.string().min(1, "Required"),
  opening_balance: optionalMoney,
  closing_balance: optionalMoney,
  bank_profile: z.string(),
}).refine((v) => !v.period_start || !v.period_end || v.period_start <= v.period_end, {
  path: ["period_end"], message: "The end date must be on or after the start date",
});
type UploadValues = z.infer<typeof uploadSchema>;

function lastMonth(): { start: string; end: string } {
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const end = new Date(now.getFullYear(), now.getMonth(), 0);
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  return { start: iso(start), end: iso(end) };
}

function UploadCard({ accounts }: { accounts: BankAccount[] }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const lm = lastMonth();
  const { register, handleSubmit, watch, formState: { errors, isSubmitting } } = useForm<UploadValues>({
    resolver: zodResolver(uploadSchema),
    defaultValues: { kind: "bank_statement", bank_account_id: accounts.length === 1 ? accounts[0].id : "",
      period_start: lm.start, period_end: lm.end, opening_balance: "", closing_balance: "", bank_profile: "" },
  });
  const kind = watch("kind");
  const acct = accounts.find((a) => a.id === watch("bank_account_id"));
  const profiles = useQuery({ queryKey: ["bank-profiles"], queryFn: () => api.get<BankProfile[]>(`${BR_API}/bank-profiles`) });
  const defaultProfile = profiles.data?.find((p) => p.bank_code === (acct?.bank_code ?? "OTHER"))?.code ?? "generic";

  return (
    <Card>
      <CardHeader>
        <CardTitle>Upload a file</CardTitle>
        <CardDescription>Excel, CSV or TXT; PDF (scanned pages are read with OCR); MT940; ISO 20022 camt.053 or other XML; OFX/QFX. Files are checked, mapped and validated before anything is accepted.</CardDescription>
      </CardHeader>
      <CardContent>
        <form noValidate className="space-y-4" onSubmit={handleSubmit(async (v) => {
          setError(null);
          if (!file) { setFileError("Choose a file"); return; }
          const form = new FormData();
          form.set("kind", v.kind);
          form.set("bank_account_id", v.bank_account_id);
          form.set("period_start", v.period_start);
          form.set("period_end", v.period_end);
          if (v.opening_balance) form.set("opening_balance", parseMoneyInput(v.opening_balance)!);
          if (v.closing_balance) form.set("closing_balance", parseMoneyInput(v.closing_balance)!);
          if (v.kind === "bank_statement" && v.bank_profile) form.set("bank_profile", v.bank_profile);
          form.set("file", file);
          try {
            const b = await api.upload<ImportBatch>(`${BR_API}/imports`, form);
            await qc.invalidateQueries({ queryKey: ["imports"] });
            nav(brPath(`/imports/${b.id}`));
          } catch (e) { setError(e instanceof ApiError ? e.message : "Upload failed"); }
        })}>
          {error && <Alert tone="danger" title="Upload refused">{error}</Alert>}
          <div className="grid gap-4 md:grid-cols-2">
            <Field label="What are you uploading?" htmlFor="kind">
              <NativeSelect id="kind" {...register("kind")}>
                <option value="bank_statement">Bank statement</option>
                <option value="cashbook">Cashbook (bank GL extract)</option>
              </NativeSelect>
            </Field>
            <Field label="Bank account" htmlFor="bank_account_id" error={errors.bank_account_id?.message}
              hint={kind === "cashbook" && acct && !acct.cashbook_account ? "This account has no linked cashbook GL account" : undefined}>
              <NativeSelect id="bank_account_id" {...register("bank_account_id")}>
                <option value="">Choose…</option>
                {accounts.filter((a) => a.status !== "closed").map((a) => (
                  <option key={a.id} value={a.id}>{a.bank_name} · {a.account_number} · {a.account_name}</option>
                ))}
              </NativeSelect>
            </Field>
            <Field label="Period start" htmlFor="period_start" error={errors.period_start?.message}>
              <Input id="period_start" type="date" {...register("period_start")} />
            </Field>
            <Field label="Period end" htmlFor="period_end" error={errors.period_end?.message}>
              <Input id="period_end" type="date" {...register("period_end")} />
            </Field>
            <Field label={`Opening balance${acct ? ` (${acct.currency})` : ""}`} htmlFor="opening_balance" error={errors.opening_balance?.message}
              hint={kind === "bank_statement" ? "As printed on the statement. Optional if the file shows it." : "Cashbook balance at the start of the period"}>
              <Input id="opening_balance" inputMode="decimal" className="num text-right" {...register("opening_balance")} />
            </Field>
            <Field label={`Closing balance${acct ? ` (${acct.currency})` : ""}`} htmlFor="closing_balance" error={errors.closing_balance?.message}
              hint="Used to prove the file is complete">
              <Input id="closing_balance" inputMode="decimal" className="num text-right" {...register("closing_balance")} />
            </Field>
          </div>
          {kind === "bank_statement" && (
            <Field label="Bank profile" htmlFor="bank_profile"
              hint={profiles.data?.find((p) => p.code === (watch("bank_profile") || defaultProfile))?.validation_status === "unverified"
                ? "Unverified profile: not yet tested against real statements from this bank. The balance checks decide whether the file was read correctly." : undefined}>
              <NativeSelect id="bank_profile" {...register("bank_profile")}>
                <option value="">Account's bank ({profiles.data?.find((p) => p.code === defaultProfile)?.name ?? "generic"})</option>
                {profiles.data?.map((p) => <option key={p.code} value={p.code}>{p.name} v{p.version}{p.validation_status === "unverified" ? " (unverified)" : ""}</option>)}
              </NativeSelect>
            </Field>
          )}
          <Field label="File" htmlFor="file" error={fileError ?? undefined} hint="Maximum 25 MB. Macro-enabled workbooks are refused. Structured statements (MT940, camt.053, OFX) need no column mapping.">
            <Input id="file" type="file" accept=".csv,.txt,.xlsx,.xls,.pdf,.xml,.sta,.mt940,.940,.fin,.ofx,.qfx" className="h-auto py-1.5"
              onChange={(e) => { setFile(e.target.files?.[0] ?? null); setFileError(null); }} />
          </Field>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-1 text-sm">
              <span className="text-muted-foreground">Templates:</span>
              {(["bank_statement", "cashbook"] as const).map((k) => (["xlsx", "csv"] as const).map((fmt) => (
                <Button key={`${k}${fmt}`} type="button" variant="link" size="sm" className="h-auto"
                  onClick={() => api.download(`${BR_API}/templates/${k}.${fmt}`, `${k === "cashbook" ? "Cashbook" : "Bank_Statement"}_Import_Template.${fmt}`)}>
                  <Download className="size-3" />{KIND_LABEL[k]} .{fmt}
                </Button>
              )))}
            </div>
            <Button type="submit" loading={isSubmitting}><Upload />Upload and check</Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

export function ImportCentrePage() {
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const accounts = useQuery({ queryKey: ["bank-accounts", ""], queryFn: () => api.get<BankAccount[]>(`${BR_API}/bank-accounts`) });
  const qs = new URLSearchParams({ ...(kind && { kind }), ...(status && { status }) }).toString();
  const imports = useQuery({ queryKey: ["imports", qs], queryFn: () => api.get<Page<ImportBatch>>(`${BR_API}/imports${qs ? `?${qs}` : ""}`) });

  return (
    <>
      <PageHeader title="Import Centre" description="Upload bank statements and cashbook extracts, map their columns, review validation and accept them for reconciliation." />
      <div className="space-y-6">
        <Can perm={BR.IMPORT}>
          {accounts.isLoading ? <Card><Spinner /></Card> : accounts.data?.length ? <UploadCard accounts={accounts.data} /> : (
            <Card><EmptyState icon={FileUp} title="Add a bank account first"
              action={<Link to={brPath("/bank-accounts")} className="text-sm font-medium text-primary hover:underline">Go to Bank Accounts</Link>}>
              Imports belong to a bank account and period.</EmptyState></Card>
          )}
        </Can>
        <Card>
          <div className="flex flex-col gap-3 border-b border-border p-4 sm:flex-row sm:items-center sm:justify-between">
            <h2 className="text-base font-semibold">Imports</h2>
            <div className="flex gap-2">
              <NativeSelect aria-label="Filter by type" className="w-44" value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="">All types</option><option value="bank_statement">Bank statements</option><option value="cashbook">Cashbooks</option>
              </NativeSelect>
              <NativeSelect aria-label="Filter by status" className="w-44" value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="">All statuses</option>
                {Object.entries(STATUS_BADGE).filter(([k]) => k !== "uploaded").map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
              </NativeSelect>
            </div>
          </div>
          {imports.isLoading ? <Spinner /> : imports.isError ? <div className="p-4"><ErrorState error={imports.error} /></div>
            : !imports.data?.items.length ? <EmptyState icon={FileUp} title="No imports yet">Uploaded files appear here with their validation status.</EmptyState> : (
              <Table>
                <THead><tr><TH>File</TH><TH>Type</TH><TH>Account · period</TH><TH className="text-right">Rows</TH><TH className="text-right">Closing balance</TH><TH>Status</TH><TH>Uploaded</TH></tr></THead>
                <TBody>{imports.data.items.map((b) => (
                  <TR key={b.id}>
                    <TD><Link to={brPath(`/imports/${b.id}`)} className="font-medium text-primary hover:underline">{b.file.name}</Link></TD>
                    <TD className="text-sm">{KIND_LABEL[b.kind]}</TD>
                    <TD className="text-sm"><p>{b.context.bank_name} {b.context.account_number}</p><p className="text-xs text-muted-foreground">{b.context.period_start} → {b.context.period_end}</p></TD>
                    <TD className="num text-right text-sm">{b.summary ? `${b.summary.valid + b.summary.warning} / ${b.summary.total_rows}` : "—"}</TD>
                    <TD className="num text-right text-sm">{formatMoney(b.summary?.closing_balance ?? null, b.context.currency)}</TD>
                    <TD>
                      <Badge tone={STATUS_BADGE[b.status].tone}>{STATUS_BADGE[b.status].label}</Badge>
                      {b.status === "validated" && b.blocking && <Badge tone="danger" className="ml-1">Errors</Badge>}
                    </TD>
                    <TD className="text-xs text-muted-foreground">{formatDateTime(b.created_at)}<br />{b.created_by}</TD>
                  </TR>
                ))}</TBody>
              </Table>
            )}
        </Card>
      </div>
    </>
  );
}
