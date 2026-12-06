import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { PageHeader } from "@/components/common";
import { Card, Field, Input, NativeSelect } from "@/components/ui";
import { api } from "@/lib/api";
import type { BankAccount } from "@/lib/types";
import { BR_API } from "../api";
import { ExceptionTable, useReconMeta } from "../components/recon";

export function ExceptionCentrePage() {
  const meta = useReconMeta();
  const accounts = useQuery({ queryKey: ["bank-accounts"], queryFn: () => api.get<BankAccount[]>(`${BR_API}/bank-accounts`) });
  const [f, setF] = useState({ bank_account_id: "", classification: "", status: "open", side: "", search: "", long_outstanding: "" });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <div className="space-y-6">
      <PageHeader title="Exception Centre"
        description="Unmatched items from the current run of every reconciliation. Classifications come from deterministic rules; change them with a reason, add notes and resolve items as you investigate." />
      <div className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Field label="Bank account" htmlFor="x-acct">
          <NativeSelect id="x-acct" value={f.bank_account_id} onChange={set("bank_account_id")}>
            <option value="">All</option>
            {accounts.data?.map((a) => <option key={a.id} value={a.id}>{a.bank_name} · {a.account_number}</option>)}
          </NativeSelect></Field>
        <Field label="Classification" htmlFor="x-class">
          <NativeSelect id="x-class" value={f.classification} onChange={set("classification")}>
            <option value="">All</option>
            {meta.data?.classifications.map((c) => <option key={c.code} value={c.code}>{c.label}</option>)}
          </NativeSelect></Field>
        <Field label="Status" htmlFor="x-status">
          <NativeSelect id="x-status" value={f.status} onChange={set("status")}>
            <option value="open">Open</option><option value="resolved">Resolved</option><option value="open,resolved">Open and resolved</option>
            <option value="cleared">Matched since</option>
          </NativeSelect></Field>
        <Field label="Side" htmlFor="x-side">
          <NativeSelect id="x-side" value={f.side} onChange={set("side")}>
            <option value="">Both</option><option value="bank">Bank statement</option><option value="book">Cashbook</option>
          </NativeSelect></Field>
        <Field label="Age" htmlFor="x-age">
          <NativeSelect id="x-age" value={f.long_outstanding} onChange={set("long_outstanding")}>
            <option value="">Any</option><option value="true">Long outstanding only</option>
          </NativeSelect></Field>
        <Field label="Search reference or description" htmlFor="x-search">
          <Input id="x-search" value={f.search} onChange={set("search")} placeholder="e.g. CHQ004530" /></Field>
      </div>
      <Card><ExceptionTable params={f} showAccount emptyText="No exceptions match these filters" /></Card>
    </div>
  );
}
