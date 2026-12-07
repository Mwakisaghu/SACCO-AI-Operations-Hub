import { Alert, Badge, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { cn } from "@/lib/utils";
import type { RunResults, Schedule } from "../types";
import { Amount, Pct } from "./common";
import { StatementTable } from "./StatementTable";

function Missing({ what, missing }: { what: string; missing?: string[] }) {
  return <Alert tone="warning" title={`${what} not prepared`}>Missing: {(missing ?? []).join("; ")}.</Alert>;
}

export function CashFlowView({ r }: { r: RunResults }) {
  const cf = r.cash_flow;
  if (!cf.prepared) return <Missing what="Statement of cash flows" missing={cf.missing} />;
  const section = (title: string, items: { label: string; amount: string }[] | undefined, total: string | undefined, totalLabel: string) => (
    <>
      <tr><td colSpan={2} className="px-4 pb-1 pt-3 text-sm font-semibold">{title}</td></tr>
      {(items ?? []).map((i) => <TR key={i.label}><TD className="pl-8">{i.label}</TD><TD className="text-right"><Amount v={i.amount} /></TD></TR>)}
      <tr className="bg-muted/40"><TD className="font-semibold">{totalLabel}</TD><TD className="text-right"><Amount v={total} strong /></TD></tr>
    </>);
  return (
    <div className="space-y-3">
      <div className="overflow-x-auto rounded-md border border-border">
        <Table><THead><tr><TH>Indirect method</TH><TH className="text-right">{r.currency}</TH></tr></THead>
          <TBody>
            {section("Operating activities", cf.operating, cf.net_operating, "Net cash from operating activities")}
            {section("Investing activities", cf.investing, cf.net_investing, "Net cash from investing activities")}
            {section("Financing activities", cf.financing, cf.net_financing, "Net cash from financing activities")}
            <TR><TD className="font-semibold">Net increase/(decrease) in cash and cash equivalents</TD><TD className="text-right"><Amount v={cf.net_change} strong /></TD></TR>
            <TR><TD>Cash and cash equivalents at the start of the period</TD><TD className="text-right"><Amount v={cf.opening_cash} /></TD></TR>
            <TR><TD className="font-semibold">At the end of the period (calculated)</TD><TD className="text-right"><Amount v={cf.closing_cash_calculated} strong /></TD></TR>
            <TR><TD>Per the statement of financial position</TD><TD className="text-right"><Amount v={cf.closing_cash_reported} /></TD></TR>
            <TR><TD>Difference</TD><TD className={cn("text-right", !cf.reconciled && "text-destructive")}><Amount v={cf.difference} /></TD></TR>
          </TBody></Table>
      </div>
      {cf.reconciled ? <Badge tone="success">Reconciles to cash and cash equivalents</Badge> : <Alert tone="warning">The cash flow does not reconcile. See the validation exceptions.</Alert>}
      {cf.notes?.map((n) => <p key={n} className="text-xs text-muted-foreground">{n}</p>)}
    </div>);
}

export function EquityView({ r }: { r: RunResults }) {
  const s = r.changes_in_equity;
  if (!s.prepared) return <Missing what="Statement of changes in equity" missing={s.missing} />;
  return (
    <div className="overflow-x-auto rounded-md border border-border">
      <Table><THead><tr><TH />{s.columns!.map((c) => <TH key={c.code} className="text-right">{c.label}</TH>)}<TH className="text-right">Total</TH></tr></THead>
        <TBody>{s.rows!.map((row) => {
          const strong = row.key === "opening" || row.key === "closing";
          return <TR key={row.key} className={strong ? "bg-muted/40" : ""}><TD className={strong ? "font-semibold" : ""}>{row.label}</TD>
            {s.columns!.map((c) => <TD key={c.code} className="text-right"><Amount v={row.values[c.code]} strong={strong} /></TD>)}
            <TD className="text-right"><Amount v={row.total} strong /></TD></TR>;
        })}</TBody></Table>
    </div>);
}

export function TrialBalanceView({ r, onAccount }: { r: RunResults; onAccount?: (n: string) => void }) {
  const tb = r.trial_balance;
  const keys = ["opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit"] as const;
  return (
    <div className="space-y-2">
      <div className="max-h-[70vh] overflow-auto rounded-md border border-border">
        <Table><THead><tr><TH>Account</TH><TH>Name</TH><TH>Report line</TH>
          {["Opening Dr", "Opening Cr", "Debits", "Credits", "Closing Dr", "Closing Cr"].map((h) => <TH key={h} className="text-right">{h}</TH>)}</tr></THead>
          <TBody>
            {tb.rows.map((row) => (
              <TR key={row.account_no}>
                <TD>{onAccount ? <button type="button" className="underline-offset-2 hover:underline" onClick={() => onAccount(row.account_no)}>{row.account_no}</button> : row.account_no}</TD>
                <TD>{row.name}</TD><TD>{row.line_label ?? <Badge tone="danger">Not mapped</Badge>}</TD>
                {keys.map((k) => <TD key={k} className="text-right"><Amount v={row[k]} /></TD>)}
              </TR>))}
            <tr className="bg-muted/40"><TD colSpan={3} className="font-semibold">Totals</TD>{keys.map((k) => <TD key={k} className="text-right"><Amount v={tb.totals[k]} strong /></TD>)}</tr>
          </TBody></Table>
      </div>
      <p className="text-sm">Debits less credits: opening <Amount v={tb.differences.opening} />, movements <Amount v={tb.differences.movement} />, closing <Amount v={tb.differences.closing} /></p>
    </div>);
}

function ScheduleCard({ s, comp }: { s: Schedule; comp: boolean }) {
  const totalRow = (label: string, t: Record<string, string> | null) => t && (
    <tr className="bg-muted/40"><TD colSpan={2} className="font-semibold">{label}</TD>
      {["opening", "debit", "credit", "amount"].map((k) => <TD key={k} className="text-right"><Amount v={t[k]} strong /></TD>)}
      {comp && <TD className="text-right"><Amount v={t.comparative} strong /></TD>}</tr>);
  return (
    <section className="space-y-2">
      <h3 className="text-sm font-semibold">{s.title}</h3>
      <div className="overflow-x-auto rounded-md border border-border">
        <Table><THead><tr><TH>Account</TH><TH>Name</TH><TH className="text-right">Start</TH><TH className="text-right">Debits</TH><TH className="text-right">Credits</TH><TH className="text-right">End / amount</TH>{comp && <TH className="text-right">Comparative</TH>}</tr></THead>
          <TBody>
            {s.rows.map((r) => <TR key={`${r.account_no}-${r.line_label}`}><TD>{r.account_no}</TD><TD>{r.name}</TD>
              <TD className="text-right"><Amount v={r.opening} /></TD><TD className="text-right"><Amount v={r.debit} /></TD><TD className="text-right"><Amount v={r.credit} /></TD>
              <TD className="text-right"><Amount v={r.amount} /></TD>{comp && <TD className="text-right"><Amount v={r.comparative} /></TD>}</TR>)}
            {!s.rows.length && <tr><TD colSpan={7} className="text-muted-foreground">No accounts are mapped to these lines.</TD></tr>}
            {totalRow("Total", s.totals)}{totalRow("Total (income statement)", s.income_statement_totals)}
          </TBody></Table>
      </div>
      {s.portfolio && (
        <div className="rounded-md border border-border p-3 text-sm">
          <p className="font-medium">Loan portfolio at {s.portfolio.as_at}: {s.portfolio.loan_count} loans, gross <Amount v={s.portfolio.gross} />, non-performing <Amount v={s.portfolio.non_performing} /> ({s.portfolio.npl_ratio ?? "n/a"}%)</p>
          <p className="text-xs text-muted-foreground">Ledger <Amount v={s.portfolio.ledger_total} />, difference <Amount v={s.portfolio.difference} />. Classification: {s.portfolio.classification_status}. {s.portfolio.note}</p>
          <Table><THead><tr><TH>Class</TH><TH className="text-right">Loans</TH><TH className="text-right">Balance</TH><TH className="text-right">Share</TH><TH className="text-right">Provision held</TH><TH className="text-right">Required</TH></tr></THead>
            <TBody>{s.portfolio.by_class.map((c) => <TR key={c.class}><TD>{c.class} {c.non_performing && <Badge tone="warning">NPL</Badge>}</TD><TD className="text-right">{c.count}</TD>
              <TD className="text-right"><Amount v={c.balance} /></TD><TD className="text-right"><Pct v={c.share_pct} /></TD><TD className="text-right"><Amount v={c.provision_held} /></TD><TD className="text-right"><Amount v={c.required_provision} /></TD></TR>)}</TBody></Table>
        </div>)}
      {s.rollforward && (
        <div className="grid gap-2 text-sm sm:grid-cols-4">
          {[["Start", "opening"], ["Charge", "charge"], ["Written off and other", "written_off_and_other"], ["End", "closing"]].map(([l, k]) =>
            <div key={k} className="rounded-md border border-border p-2"><p className="text-xs text-muted-foreground">Allowance: {l}</p><Amount v={s.rollforward![k]} strong /></div>)}
          {s.rollforward.portfolio_difference !== undefined && <p className="text-xs text-muted-foreground sm:col-span-4">Per the loan portfolio <Amount v={s.rollforward.portfolio_provision} />, difference <Amount v={s.rollforward.portfolio_difference} /></p>}
        </div>)}
      {s.register && <p className="text-sm">Fixed asset register ({s.register.label}): net book value <Amount v={s.register.totals.nbv_closing} />, ledger <Amount v={s.register.ledger_total} />, difference <Amount v={s.register.difference} /></p>}
    </section>);
}

export function SchedulesView({ r }: { r: RunResults }) {
  return <div className="space-y-6">{r.schedules.map((s) => <ScheduleCard key={s.code} s={s} comp={!!r.comparative_period} />)}</div>;
}

export function VarianceView({ r, onAccount }: { r: RunResults; onAccount?: (n: string) => void }) {
  const hasComp = !!r.comparative_period, hasBud = !!r.budget_period;
  const labels = Object.fromEntries(r.statements.sci.lines.map((l) => [l.code, l.label]));
  return (
    <div className="space-y-6">
      {!hasComp && !hasBud && <Alert tone="info">Choose a comparative dataset or a budget when you create a run to see variances.</Alert>}
      <p className="text-xs text-muted-foreground">Significant: a change of at least {r.settings.significant_percent}% and {r.settings.materiality} {r.currency} (Settings). Percentages are changes in size; n/m means not meaningful.</p>
      <section className="space-y-2"><h3 className="text-sm font-semibold">{r.statements.sci.title}</h3>
        <StatementTable lines={r.statements.sci.lines.filter((l) => l.kind !== "header")} columns={["current", ...(hasComp ? ["comparative"] : []), ...(hasBud ? ["budget"] : [])]} onAccount={onAccount} /></section>
      <section className="space-y-2"><h3 className="text-sm font-semibold">{r.statements.sfp.title}</h3>
        <StatementTable lines={r.statements.sfp.lines.filter((l) => l.kind !== "header")} columns={["current", ...(hasComp ? ["comparative"] : [])]} onAccount={onAccount} /></section>
      {r.top_movements.length > 0 && <section className="space-y-2"><h3 className="text-sm font-semibold">Largest account movements</h3>
        <Table><THead><tr><TH>Account</TH><TH>Report line</TH><TH className="text-right">Current</TH><TH className="text-right">Comparative</TH><TH className="text-right">Change</TH></tr></THead>
          <TBody>{r.top_movements.map((m) => <TR key={m.account_no}><TD>{m.account_no} {m.name}</TD><TD>{m.line_label}</TD>
            <TD className="text-right"><Amount v={m.current} /></TD><TD className="text-right"><Amount v={m.comparative} /></TD><TD className="text-right"><Amount v={m.change} strong /></TD></TR>)}</TBody></Table></section>}
      <section className="space-y-2"><h3 className="text-sm font-semibold">Key indicators</h3>
        <Table><THead><tr><TH>Indicator</TH><TH className="text-right">Current</TH><TH className="text-right">Comparative</TH><TH>Note</TH></tr></THead>
          <TBody>{r.indicators.map((i) => <TR key={i.code}><TD>{i.label}</TD><TD className="text-right"><Pct v={i.value} note={i.unavailable} /></TD>
            <TD className="text-right"><Pct v={i.comparative} /></TD><TD className="text-xs text-muted-foreground">{i.unavailable ?? i.note}</TD></TR>)}</TBody></Table></section>
      {r.segments && <section className="space-y-2"><h3 className="text-sm font-semibold">Results by {r.segments.label.toLowerCase()}</h3>
        <Table><THead><tr><TH>{r.segments.label}</TH>{r.segments.totals.map((t) => <TH key={t} className="text-right">{labels[t] ?? t}</TH>)}</tr></THead>
          <TBody>{r.segments.rows.map((s) => <TR key={s.value}><TD>{s.value}</TD>{r.segments!.totals.map((t) => <TD key={t} className="text-right"><Amount v={s[t]} /></TD>)}</TR>)}</TBody></Table></section>}
    </div>);
}
