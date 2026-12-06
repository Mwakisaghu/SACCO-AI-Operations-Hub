import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui";
import type { ImportDetail } from "@/lib/types";
import { formatMoney } from "@/lib/utils";

const FORMAT_LABEL: Record<string, string> = {
  mt940: "SWIFT MT940", camt053: "ISO 20022 camt.053", ofx: "OFX/QFX", xml: "XML (record-based)", pdf: "PDF",
  csv: "CSV", txt: "Text", xlsx: "Excel", xls: "Excel (legacy)",
};
const METHOD_LABEL: Record<string, string> = {
  pdf_text: "Selectable PDF text", ocr: "OCR (scanned PDF)", "pdf_text+ocr": "PDF text + OCR for scanned pages",
  mt940: "Structured fields", camt053: "Structured fields", ofx: "Structured fields", xml_records: "Repeated XML records",
};

/** Where the data came from and how it was read: source format, bank profile, extraction method and confidence. */
export function StatementPanel({ b }: { b: ImportDetail }) {
  const st = b.statement;
  const prof = b.bank_profile;
  if (!st && !prof) return null;
  const ext = st?.extraction ?? {};
  const conf = ext.confidence;
  return (
    <Card>
      <CardHeader><CardTitle>Statement source</CardTitle></CardHeader>
      <CardContent className="grid gap-4 text-sm md:grid-cols-3">
        <div>
          <p className="text-xs text-muted-foreground">Format</p>
          <p className="font-medium">{FORMAT_LABEL[st?.source_format ?? b.file.format] ?? b.file.format}</p>
          {ext.method && <p className="text-xs text-muted-foreground">{METHOD_LABEL[ext.method] ?? ext.method}</p>}
        </div>
        {prof && (
          <div>
            <p className="text-xs text-muted-foreground">Bank profile</p>
            <p className="font-medium">{prof.name} v{prof.version}</p>
            {prof.validation_status === "unverified"
              ? <Badge tone="warning" title="Not yet tested against real statements from this bank">Unverified profile</Badge>
              : <Badge tone={prof.validation_status === "verified" ? "success" : "neutral"}>{prof.validation_status}</Badge>}
          </div>
        )}
        {conf && (
          <div>
            <p className="text-xs text-muted-foreground">Extraction confidence</p>
            <Badge tone={conf === "high" ? "success" : conf === "medium" ? "warning" : "danger"}>{conf}</Badge>
            {ext.ocr_pages && ext.ocr_pages.length > 0 && (
              <p className="mt-1 text-xs text-muted-foreground">OCR ({ext.ocr_provider}) on page(s) {ext.ocr_pages.join(", ")} · mean confidence {ext.ocr_mean_confidence}%</p>
            )}
          </div>
        )}
        {st?.account && <div><p className="text-xs text-muted-foreground">Account in file</p><p className="num font-medium">{st.account}</p></div>}
        {(st?.opening_balance || st?.closing_balance) && (
          <div><p className="text-xs text-muted-foreground">Balances in file</p>
            <p className="num">{formatMoney(st.opening_balance, st.currency ?? undefined)} → {formatMoney(st.closing_balance, st.currency ?? undefined)}</p></div>
        )}
        {st?.statement_reference && <div><p className="text-xs text-muted-foreground">Statement reference</p><p className="font-medium">{st.statement_reference}</p></div>}
        {ext.note && <p className="text-sm text-warning md:col-span-3">{ext.note}</p>}
        {ext.ignored_lines && ext.ignored_lines.length > 0 && (
          <details className="md:col-span-3">
            <summary className="cursor-pointer text-sm font-medium">{ext.ignored_lines.length} text line(s) not imported (page headers, footers, notes)</summary>
            <ul className="mt-2 max-h-48 overflow-auto rounded-md bg-muted/60 p-3 text-xs">
              {ext.ignored_lines.map((l, i) => <li key={i}><span className="text-muted-foreground">p.{l.page}</span> {l.text}</li>)}
            </ul>
          </details>
        )}
      </CardContent>
    </Card>
  );
}
