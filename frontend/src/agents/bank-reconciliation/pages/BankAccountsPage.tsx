import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Banknote, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Can, ConfirmDialog, EmptyState, ErrorState, PageHeader } from "@/components/common";
import {
  Alert, Badge, Button, Card, Dialog, DialogContent, Field, Input, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR, Textarea,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { BR, type BankAccount, type CashbookAccount } from "@/lib/types";
import { BR_API } from "../api";
import { formatMoney, parseMoneyInput } from "@/lib/utils";

const BANKS: { code: string; name: string }[] = [
  { code: "NCBA", name: "NCBA Bank" }, { code: "KCB", name: "KCB Bank" },
  { code: "COOP", name: "Co-operative Bank" }, { code: "EQUITY", name: "Equity Bank" }, { code: "OTHER", name: "Other" },
];

function splitCodes(s: string) {
  return s.split(",").map((x) => x.trim()).filter(Boolean);
}

export const bankAccountSchema = z.object({
  bank_code: z.enum(["NCBA", "KCB", "COOP", "EQUITY", "OTHER"]),
  bank_name: z.string().trim().min(2, "Required"),
  branch: z.string().trim().max(100).optional(),
  account_name: z.string().trim().min(2, "Required"),
  account_number: z.string().trim().min(3, "At least 3 characters").regex(/^[A-Za-z0-9 -]+$/, "Letters, digits, spaces and hyphens only"),
  currency: z.string().regex(/^[A-Z]{3}$/, "3-letter ISO code, e.g. KES"),
  cashbook_account_id: z.string().optional(),
  opening_balance: z.string().refine((v) => parseMoneyInput(v) !== null, "Enter an amount with up to 2 decimal places"),
  status: z.enum(["active", "inactive", "closed"]),
  description: z.string().max(2000).optional(),
});
type FormValues = z.infer<typeof bankAccountSchema>;

const statusTone = { active: "success", inactive: "warning", closed: "neutral" } as const;

function BankAccountForm({ account, onDone }: { account?: BankAccount; onDone: () => void }) {
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const cashbooks = useQuery({ queryKey: ["cashbook-accounts"], queryFn: () => api.get<CashbookAccount[]>(`${BR_API}/cashbook-accounts`) });
  const { register, handleSubmit, setValue, setError: setFieldError, formState: { errors, isSubmitting } } = useForm<FormValues>({
    resolver: zodResolver(bankAccountSchema),
    defaultValues: account ? {
      bank_code: account.bank_code ?? "OTHER", bank_name: account.bank_name, branch: account.branch ?? "",
      account_name: account.account_name, account_number: account.account_number, currency: account.currency,
      cashbook_account_id: account.cashbook_account_id ?? "", opening_balance: account.opening_balance,
      status: account.status, description: account.description ?? "",
    } : { bank_code: "NCBA", bank_name: "NCBA Bank", currency: "KES", opening_balance: "0.00", status: "active", cashbook_account_id: "" },
  });

  return (
    <form noValidate className="space-y-4" onSubmit={handleSubmit(async (v) => {
      setError(null);
      const payload = {
        ...v, opening_balance: parseMoneyInput(v.opening_balance),
        cashbook_account_id: v.cashbook_account_id || null, branch: v.branch || null, description: v.description || null,
      };
      try {
        if (account) await api.patch(`${BR_API}/bank-accounts/${account.id}`, payload);
        else await api.post(`${BR_API}/bank-accounts`, payload);
        await qc.invalidateQueries({ queryKey: ["bank-accounts"] });
        onDone();
      } catch (e) {
        if (e instanceof ApiError) {
          Object.entries(e.fieldErrors()).forEach(([f, m]) => setFieldError(f as keyof FormValues, { message: m }));
          setError(e.message);
        } else setError("Save failed");
      }
    })}>
      {error && <Alert tone="danger">{error}</Alert>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Bank" htmlFor="bank_code" error={errors.bank_code?.message}>
          <NativeSelect id="bank_code" {...register("bank_code", {
            onChange: (e) => { const b = BANKS.find((x) => x.code === e.target.value); if (b && b.code !== "OTHER") setValue("bank_name", b.name); },
          })}>{BANKS.map((b) => <option key={b.code} value={b.code}>{b.name}</option>)}</NativeSelect>
        </Field>
        <Field label="Bank name" htmlFor="bank_name" error={errors.bank_name?.message}>
          <Input id="bank_name" {...register("bank_name")} aria-invalid={!!errors.bank_name} />
        </Field>
        <Field label="Account name" htmlFor="account_name" error={errors.account_name?.message}>
          <Input id="account_name" {...register("account_name")} aria-invalid={!!errors.account_name} />
        </Field>
        <Field label="Account number" htmlFor="account_number" error={errors.account_number?.message}>
          <Input id="account_number" className="num" {...register("account_number")} aria-invalid={!!errors.account_number} />
        </Field>
        <Field label="Branch" htmlFor="branch" error={errors.branch?.message}><Input id="branch" {...register("branch")} /></Field>
        <Field label="Currency" htmlFor="currency" error={errors.currency?.message}>
          <Input id="currency" maxLength={3} {...register("currency", { setValueAs: (v: string) => v.toUpperCase() })} aria-invalid={!!errors.currency} />
        </Field>
        <Field label="Cashbook GL account" htmlFor="cashbook_account_id" error={errors.cashbook_account_id?.message}
          hint={cashbooks.data?.length === 0 ? "No GL accounts yet — add one below the table" : undefined}>
          <NativeSelect id="cashbook_account_id" {...register("cashbook_account_id")}>
            <option value="">— Not linked —</option>
            {cashbooks.data?.map((c) => <option key={c.id} value={c.id}>{c.gl_account_no} · {c.name} ({c.currency})</option>)}
          </NativeSelect>
        </Field>
        <Field label="Opening balance" htmlFor="opening_balance" error={errors.opening_balance?.message}>
          <Input id="opening_balance" inputMode="decimal" className="num text-right" {...register("opening_balance")} aria-invalid={!!errors.opening_balance} />
        </Field>
        <Field label="Status" htmlFor="status">
          <NativeSelect id="status" {...register("status")}>
            <option value="active">Active</option><option value="inactive">Inactive</option><option value="closed">Closed</option>
          </NativeSelect>
        </Field>
      </div>
      <Field label="Description" htmlFor="description"><Textarea id="description" {...register("description")} /></Field>
      <div className="flex justify-end gap-2 pt-2">
        <Button type="button" variant="outline" onClick={onDone}>Cancel</Button>
        <Button type="submit" loading={isSubmitting}>{account ? "Save changes" : "Create account"}</Button>
      </div>
    </form>
  );
}

function CashbookAccountForm({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient();
  const schema = z.object({
    gl_account_no: z.string().trim().min(1, "Required"), name: z.string().trim().min(1, "Required"),
    currency: z.string().regex(/^[A-Z]{3}$/, "3-letter ISO code"), source_system: z.string().optional(),
    external_codes: z.string().max(400),
  });
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<z.infer<typeof schema>>({
    resolver: zodResolver(schema), defaultValues: { currency: "KES", source_system: "Business Central", external_codes: "" },
  });
  return (
    <form noValidate className="space-y-4" onSubmit={handleSubmit(async (v) => {
      setError(null);
      try { await api.post(`${BR_API}/cashbook-accounts`, { ...v, external_codes: splitCodes(v.external_codes) }); await qc.invalidateQueries({ queryKey: ["cashbook-accounts"] }); onDone(); }
      catch (e) { setError(e instanceof ApiError ? e.message : "Save failed"); }
    })}>
      {error && <Alert tone="danger">{error}</Alert>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="GL account no." htmlFor="gl" error={errors.gl_account_no?.message}><Input id="gl" {...register("gl_account_no")} /></Field>
        <Field label="Currency" htmlFor="cbcur" error={errors.currency?.message}>
          <Input id="cbcur" maxLength={3} {...register("currency", { setValueAs: (v: string) => v.toUpperCase() })} />
        </Field>
      </div>
      <Field label="Name" htmlFor="cbname" error={errors.name?.message}><Input id="cbname" {...register("name")} /></Field>
      <Field label="Source system" htmlFor="cbsrc"><Input id="cbsrc" {...register("source_system")} /></Field>
      <Field label="Other codes for this account in exports" htmlFor="cbcodes"
        hint="Comma-separated. Business Central bank ledger exports show the bank account code (e.g. NCBA-OPS), not the G/L number.">
        <Input id="cbcodes" placeholder="e.g. NCBA-OPS" {...register("external_codes")} />
      </Field>
      <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={onDone}>Cancel</Button><Button type="submit" loading={isSubmitting}>Add GL account</Button></div>
    </form>
  );
}

export function BankAccountsPage() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [editing, setEditing] = useState<BankAccount | "new" | null>(null);
  const [deleting, setDeleting] = useState<BankAccount | null>(null);
  const [addingGl, setAddingGl] = useState(false);
  const qs = new URLSearchParams({ ...(search && { search }), ...(status && { status }) }).toString();
  const accounts = useQuery({ queryKey: ["bank-accounts", qs], queryFn: () => api.get<BankAccount[]>(`${BR_API}/bank-accounts${qs ? `?${qs}` : ""}`) });
  const cashbooks = useQuery({ queryKey: ["cashbook-accounts"], queryFn: () => api.get<CashbookAccount[]>(`${BR_API}/cashbook-accounts`) });
  const del = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) => api.post(`${BR_API}/bank-accounts/${id}/delete`, { reason }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["bank-accounts"] }),
  });
  const manage = can(BR.ACCOUNTS_MANAGE);

  return (
    <>
      <PageHeader title="Bank Accounts" description="Bank accounts reconciled by this organisation and the cashbook GL account each one reconciles against."
        actions={<Can perm={BR.ACCOUNTS_MANAGE}><Button onClick={() => setEditing("new")}><Plus />New bank account</Button></Can>} />
      <Card>
        <div className="flex flex-col gap-3 border-b border-border p-4 sm:flex-row">
          <div className="relative flex-1">
            <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
            <Input aria-label="Search bank accounts" placeholder="Search by bank, account name or number" className="pl-9" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <NativeSelect aria-label="Filter by status" className="sm:w-44" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option><option value="closed">Closed</option>
          </NativeSelect>
        </div>
        {accounts.isLoading ? <Spinner /> : accounts.isError ? <div className="p-4"><ErrorState error={accounts.error} /></div>
          : accounts.data!.length === 0 ? (
            <EmptyState icon={Banknote} title={search || status ? "No accounts match your filters" : "No bank accounts yet"}
              action={manage && !search && !status ? <Button onClick={() => setEditing("new")}><Plus />Add the first bank account</Button> : undefined}>
              {!search && !status && "Add each bank account you reconcile, with its opening balance and linked cashbook GL account."}
            </EmptyState>
          ) : (
            <Table>
              <THead><tr><TH>Bank</TH><TH>Account</TH><TH>Cashbook GL</TH><TH className="text-right">Opening balance</TH><TH>Status</TH>{manage && <TH className="w-24"><span className="sr-only">Actions</span></TH>}</tr></THead>
              <TBody>
                {accounts.data!.map((a) => (
                  <TR key={a.id}>
                    <TD><p className="font-medium">{a.bank_name}</p><p className="text-xs text-muted-foreground">{a.branch ?? "—"}</p></TD>
                    <TD><p>{a.account_name}</p><p className="num text-xs text-muted-foreground">{a.account_number}</p></TD>
                    <TD>{a.cashbook_account ? <span className="num">{a.cashbook_account.gl_account_no}</span> : <Badge tone="warning">Not linked</Badge>}</TD>
                    <TD className="num text-right">{formatMoney(a.opening_balance, a.currency)}</TD>
                    <TD><Badge tone={statusTone[a.status]}>{a.status}</Badge></TD>
                    {manage && <TD>
                      <div className="flex justify-end gap-1">
                        <Button variant="ghost" size="icon" aria-label={`Edit ${a.account_name}`} onClick={() => setEditing(a)}><Pencil /></Button>
                        <Button variant="ghost" size="icon" aria-label={`Delete ${a.account_name}`} onClick={() => setDeleting(a)}><Trash2 /></Button>
                      </div>
                    </TD>}
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
      </Card>

      <Card className="mt-6">
        <div className="flex items-center justify-between border-b border-border px-5 py-4">
          <div><h2 className="text-base font-semibold">Cashbook GL accounts</h2><p className="text-sm text-muted-foreground">Bank GL accounts in your accounting system.</p></div>
          <Can perm={BR.ACCOUNTS_MANAGE}><Button variant="outline" size="sm" onClick={() => setAddingGl(true)}><Plus />Add GL account</Button></Can>
        </div>
        {cashbooks.isLoading ? <Spinner /> : !cashbooks.data?.length ? <p className="px-5 py-6 text-sm text-muted-foreground">No GL accounts recorded.</p> : (
          <Table><THead><tr><TH>GL account</TH><TH>Name</TH><TH>Currency</TH><TH>Source system</TH><TH>Other codes</TH>{manage && <TH><span className="sr-only">Actions</span></TH>}</tr></THead>
            <TBody>{cashbooks.data.map((c) => (
              <TR key={c.id}><TD className="num">{c.gl_account_no}</TD><TD>{c.name}</TD><TD>{c.currency}</TD><TD>{c.source_system ?? "—"}</TD>
                <TD className="text-sm">{c.external_codes.length ? c.external_codes.join(", ") : "—"}</TD>
                {manage && <TD className="text-right"><Button variant="ghost" size="sm" onClick={async () => {
                  const v = window.prompt(`Other codes for GL ${c.gl_account_no} (comma-separated)`, c.external_codes.join(", "));
                  if (v === null) return;
                  await api.patch(`${BR_API}/cashbook-accounts/${c.id}`, { external_codes: splitCodes(v) });
                  await qc.invalidateQueries({ queryKey: ["cashbook-accounts"] });
                }}>Edit codes</Button></TD>}
              </TR>
            ))}</TBody>
          </Table>
        )}
      </Card>

      <Dialog open={editing !== null} onOpenChange={(o) => !o && setEditing(null)}>
        {editing !== null && (
          <DialogContent className="max-w-2xl" title={editing === "new" ? "New bank account" : "Edit bank account"}>
            <BankAccountForm account={editing === "new" ? undefined : editing} onDone={() => setEditing(null)} />
          </DialogContent>
        )}
      </Dialog>
      <Dialog open={addingGl} onOpenChange={setAddingGl}>
        {addingGl && <DialogContent title="Add cashbook GL account"><CashbookAccountForm onDone={() => setAddingGl(false)} /></DialogContent>}
      </Dialog>
      <ConfirmDialog open={!!deleting} onOpenChange={(o) => !o && setDeleting(null)} destructive requireReason
        title="Delete bank account?" confirmLabel="Delete account"
        description={`${deleting?.bank_name} ${deleting?.account_number} will be hidden from use. Its history and audit trail are kept.`}
        onConfirm={async (reason) => { await del.mutateAsync({ id: deleting!.id, reason }); }} />
    </>
  );
}
