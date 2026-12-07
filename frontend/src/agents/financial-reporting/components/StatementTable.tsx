import { ChevronDown, ChevronRight } from "lucide-react";
import { Fragment, useState } from "react";
import { Table, TBody, TD, TH, THead } from "@/components/ui";
import { cn } from "@/lib/utils";
import type { StatementLine } from "../types";
import { Amount, Pct } from "./common";

const COL_LABEL: Record<string, string> = { current: "Current", opening: "Start of period", comparative: "Comparative", budget: "Budget", ytd: "Year to date" };

/** A statement with its columns; each line expands to the accounts behind it, and an account opens its source records. */
export function StatementTable({ lines, columns, onAccount, variance = true }: {
  lines: StatementLine[]; columns: string[]; onAccount?: (accountNo: string) => void; variance?: boolean;
}) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const hasComp = variance && columns.includes("comparative");
  const hasBud = variance && columns.includes("budget");
  const toggle = (c: string) => setOpen((s) => { const n = new Set(s); if (n.has(c)) n.delete(c); else n.add(c); return n; });
  const span = 1 + columns.length + (hasComp ? 2 : 0) + (hasBud ? 2 : 0);
  return (
    <div className="overflow-x-auto rounded-md border border-border">
      <Table>
        <THead><tr>
          <TH className="min-w-72">Line</TH>
          {columns.map((c) => <TH key={c} className="text-right">{COL_LABEL[c] ?? c}</TH>)}
          {hasComp && <><TH className="text-right">Change</TH><TH className="text-right">%</TH></>}
          {hasBud && <><TH className="text-right">Variance</TH><TH className="text-right">%</TH></>}
        </tr></THead>
        <TBody>
          {lines.map((ln) => {
            if (ln.kind === "header") {
              return <tr key={ln.code}><td colSpan={span} className="px-4 pb-1 pt-3 text-sm font-semibold" style={{ paddingLeft: `${1 + ln.level * 1.25}rem` }}>{ln.label}</td></tr>;
            }
            const total = ln.kind === "total";
            const expandable = !!ln.accounts?.length;
            const isOpen = open.has(ln.code);
            return (
              <Fragment key={ln.code}>
                <tr className={cn(total && "bg-muted/40", "hover:bg-muted/40")}>
                  <TD className={cn("py-2", (total || ln.strong) && "font-semibold")} style={{ paddingLeft: `${1 + ln.level * 1.25}rem` }}>
                    {expandable ? (
                      <button type="button" className="inline-flex items-center gap-1 text-left hover:underline" aria-expanded={isOpen} onClick={() => toggle(ln.code)}>
                        {isOpen ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}{ln.label}
                        <span className="ml-1 text-xs font-normal text-muted-foreground">({ln.accounts!.length})</span>
                      </button>) : ln.label}
                    {ln.significant && <span className="ml-2 rounded bg-warning-bg px-1.5 text-[11px] font-medium text-warning" title="Significant movement">significant</span>}
                  </TD>
                  {columns.map((c) => <TD key={c} className="py-2 text-right"><Amount v={ln[c as keyof StatementLine] as string | null} strong={total} /></TD>)}
                  {hasComp && <><TD className="py-2 text-right"><Amount v={ln.change} /></TD><TD className="py-2 text-right"><Pct v={ln.change_pct} note={ln.change_note} /></TD></>}
                  {hasBud && <><TD className={cn("py-2 text-right", ln.favourable === false && "text-destructive")}><Amount v={ln.variance} /></TD><TD className="py-2 text-right"><Pct v={ln.variance_pct} /></TD></>}
                </tr>
                {isOpen && ln.accounts!.map((a) => (
                  <tr key={`${ln.code}-${a.account_no}`} className="text-xs text-muted-foreground">
                    <td className="py-1 pr-4" style={{ paddingLeft: `${2.5 + ln.level * 1.25}rem` }}>
                      {onAccount ? <button type="button" className="hover:text-foreground hover:underline" onClick={() => onAccount(a.account_no)}>{a.account_no} {a.name}</button> : `${a.account_no} ${a.name ?? ""}`}
                    </td>
                    {columns.map((c) => <td key={c} className="px-4 py-1 text-right"><Amount v={a[c as keyof typeof a] as string | null} /></td>)}
                    {hasComp && <><td className="px-4 py-1 text-right"><Amount v={a.change} /></td><td /></>}
                    {hasBud && <><td /><td /></>}
                  </tr>))}
              </Fragment>);
          })}
        </TBody>
      </Table>
    </div>
  );
}
