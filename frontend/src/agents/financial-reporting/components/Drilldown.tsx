import { useQuery } from "@tanstack/react-query";
import { ErrorState } from "@/components/common";
import { Badge, Dialog, DialogContent, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { api } from "@/lib/api";
import { FR_API } from "../api";
import type { Drilldown } from "../types";
import { Amount } from "./common";

/** Every source record behind one account's figures: the balance rows (with the file's own values) or G/L entries. */
export function DrilldownDialog({ datasetId, accountNo, onClose }: { datasetId: string; accountNo: string | null; onClose: () => void }) {
  const q = useQuery({
    queryKey: ["fr-drill", datasetId, accountNo], enabled: !!accountNo,
    queryFn: () => api.get<Drilldown>(`${FR_API}/datasets/${datasetId}/accounts/${encodeURIComponent(accountNo!)}`),
  });
  const d = q.data;
  return (
    <Dialog open={!!accountNo} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent title={`Account ${accountNo ?? ""}${d?.account ? ` · ${d.account.name}` : ""}`}
        description={d ? `Source records in "${d.dataset.label}"${d.mapping ? `, mapped to ${d.mapping.line_code} (${d.mapping.status})` : ", not mapped"}` : "Loading source records"}
        className="max-w-4xl">
        {q.isLoading && <Spinner />}
        {q.isError && <ErrorState error={q.error} />}
        {d && (
          <div className="max-h-[60vh] space-y-4 overflow-auto text-sm">
            <Table>
              <THead><tr><TH>Source row</TH><TH>Dimensions</TH><TH className="text-right">Opening</TH><TH className="text-right">Debits</TH><TH className="text-right">Credits</TH><TH className="text-right">Closing</TH></tr></THead>
              <TBody>{d.balances.map((b) => (
                <TR key={b.id}>
                  <TD>{b.source_row ?? "from G/L entries"}</TD>
                  <TD>{Object.entries(b.dimensions).map(([k, v]) => <Badge key={k} tone="neutral">{k}: {v}</Badge>)}</TD>
                  <TD className="text-right"><Amount v={b.opening} /></TD><TD className="text-right"><Amount v={b.debit} /></TD>
                  <TD className="text-right"><Amount v={b.credit} /></TD><TD className="text-right"><Amount v={b.closing} /></TD>
                </TR>))}</TBody>
            </Table>
            {d.balances.some((b) => b.raw) && (
              <div><p className="mb-1 font-medium">Values exactly as in the file</p>
                {d.balances.filter((b) => b.raw).map((b) => (
                  <p key={b.id} className="font-mono text-xs">Row {b.source_row}: {Object.entries(b.raw!).map(([k, v]) => `${k}=${v}`).join(" · ")}</p>))}
              </div>)}
            {d.entries && (
              <div><p className="mb-1 font-medium">G/L entries ({d.entries_total}{d.entries.length < (d.entries_total ?? 0) ? `, first ${d.entries.length} shown` : ""})</p>
                <Table>
                  <THead><tr><TH>Date</TH><TH>Entry</TH><TH>Document</TH><TH>Description</TH><TH className="text-right">Debit</TH><TH className="text-right">Credit</TH><TH>Row</TH></tr></THead>
                  <TBody>{d.entries.map((e) => (
                    <TR key={e.id} className={e.in_period ? "" : "text-muted-foreground"}>
                      <TD className="whitespace-nowrap">{e.posting_date}{!e.in_period && " (opening)"}</TD><TD>{e.entry_no}</TD><TD>{e.document_no}</TD>
                      <TD>{e.description}</TD><TD className="text-right"><Amount v={e.debit} /></TD><TD className="text-right"><Amount v={e.credit} /></TD><TD>{e.source_row}</TD>
                    </TR>))}</TBody>
                </Table>
              </div>)}
          </div>)}
      </DialogContent>
    </Dialog>
  );
}
