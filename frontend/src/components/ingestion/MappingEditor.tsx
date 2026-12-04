/**
 * Shared column-mapping editor (Mapping Studio). Agent-agnostic: driven entirely
 * by a target schema's field definitions and the file's headers.
 */
import { CheckCircle2, CircleAlert } from "lucide-react";
import { Badge, Field, Input, Label, NativeSelect, Table, TBody, TD, TH, THead } from "@/components/ui";
import type { MappingConfig, TargetSchema } from "@/lib/types";
import { cn } from "@/lib/utils";

const AMOUNT_FIELDS = new Set(["debit", "credit", "amount", "dc_indicator"]);
const AMOUNT_MODE_FIELDS: Record<MappingConfig["amount_mode"], string[]> = {
  debit_credit: ["debit", "credit"],
  signed: ["amount"],
  amount_with_indicator: ["amount", "dc_indicator"],
};

/** Client-side mirror of the server's structural checks, for instant feedback. */
export function mappingProblems(cfg: MappingConfig, schema: TargetSchema, headers: string[]): string[] {
  const out: string[] = [];
  const used = Object.values(cfg.columns);
  const dupes = used.filter((c, i) => used.indexOf(c) !== i);
  if (dupes.length) out.push(`Each column can map to one field only (${[...new Set(dupes)].join(", ")})`);
  for (const [f, c] of Object.entries(cfg.columns)) if (!headers.includes(c)) out.push(`Column "${c}" (${f}) is not in the file`);
  for (const f of schema.fields) {
    if (f.required && !AMOUNT_FIELDS.has(f.name) && !cfg.columns[f.name]) out.push(`${f.label} is required`);
  }
  if (schema.has_amounts) {
    for (const f of AMOUNT_MODE_FIELDS[cfg.amount_mode]) {
      if (!cfg.columns[f]) out.push(`${schema.fields.find((x) => x.name === f)?.label ?? f} column is required for this amount layout`);
    }
  }
  return out;
}

export function MappingEditor({ schema, headers, value, onChange, preview, sheetNames, disabled }: {
  schema: TargetSchema; headers: string[]; value: MappingConfig; onChange: (v: MappingConfig) => void;
  preview?: string[][]; sheetNames?: string[]; disabled?: boolean;
}) {
  const set = (patch: Partial<MappingConfig>) => onChange({ ...value, ...patch });
  const setColumn = (field: string, col: string) => {
    const columns = { ...value.columns };
    if (col) columns[field] = col; else delete columns[field];
    set({ columns });
  };
  const setMode = (mode: MappingConfig["amount_mode"]) => {
    const columns = { ...value.columns };
    for (const f of AMOUNT_FIELDS) if (!AMOUNT_MODE_FIELDS[mode].includes(f)) delete columns[f];
    set({ amount_mode: mode, columns });
  };
  const fields = schema.fields.filter((f) => !AMOUNT_FIELDS.has(f.name) || AMOUNT_MODE_FIELDS[value.amount_mode].includes(f.name));
  const mappedCols = new Map(Object.entries(value.columns).map(([f, c]) => [c, f]));
  const problems = mappingProblems(value, schema, headers);

  return (
    <fieldset disabled={disabled} className="space-y-6">
      {schema.has_amounts && (
        <div>
          <Label>How are amounts laid out?</Label>
          <div className="mt-2 grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="Amount layout">
            {([
              ["debit_credit", "Separate Debit and Credit columns"],
              ["signed", "One Amount column (+/-)"],
              ["amount_with_indicator", "Amount + CR/DR column"],
            ] as const).map(([mode, label]) => (
              <label key={mode} className={cn("flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-sm",
                value.amount_mode === mode ? "border-primary bg-accent" : "border-input")}>
                <input type="radio" name="amount_mode" checked={value.amount_mode === mode} onChange={() => setMode(mode)} />{label}
              </label>
            ))}
          </div>
        </div>
      )}

      <div className="grid gap-x-6 gap-y-4 md:grid-cols-2">
        {fields.map((f) => (
          <Field key={f.name} htmlFor={`map-${f.name}`} label={`${f.label}${f.required ? " *" : ""}`} hint={f.help || undefined}>
            <NativeSelect id={`map-${f.name}`} value={value.columns[f.name] ?? ""} onChange={(e) => setColumn(f.name, e.target.value)}
              aria-invalid={f.required && !value.columns[f.name]}>
              <option value="">— Not in this file —</option>
              {headers.map((h) => <option key={h} value={h}>{h}{mappedCols.get(h) && mappedCols.get(h) !== f.name ? " (in use)" : ""}</option>)}
            </NativeSelect>
          </Field>
        ))}
      </div>

      <details className="rounded-md border border-border p-4" open={value.amount_mode !== "debit_credit"}>
        <summary className="cursor-pointer text-sm font-medium">Number, date and row options</summary>
        <div className="mt-4 grid gap-4 md:grid-cols-3">
          {value.amount_mode === "signed" && (
            <Field label="A positive amount means" htmlFor="pos">
              <NativeSelect id="pos" value={value.signed_positive_means} onChange={(e) => set({ signed_positive_means: e.target.value as "credit" | "debit" })}>
                <option value="credit">Credit</option><option value="debit">Debit</option>
              </NativeSelect>
            </Field>
          )}
          {value.amount_mode === "amount_with_indicator" && (<>
            <Field label="Credit markers" htmlFor="cri" hint="Comma-separated, e.g. CR, C">
              <Input id="cri" value={value.credit_indicators.join(", ")} onChange={(e) => set({ credit_indicators: splitList(e.target.value) })} />
            </Field>
            <Field label="Debit markers" htmlFor="dri" hint="Comma-separated, e.g. DR, D">
              <Input id="dri" value={value.debit_indicators.join(", ")} onChange={(e) => set({ debit_indicators: splitList(e.target.value) })} />
            </Field>
          </>)}
          <Field label="Date format" htmlFor="dfmt" hint="Blank = detect. e.g. %d/%m/%Y">
            <Input id="dfmt" value={value.date_format ?? ""} onChange={(e) => set({ date_format: e.target.value || null })} />
          </Field>
          <Field label="Ambiguous dates are" htmlFor="dfirst">
            <NativeSelect id="dfirst" value={value.day_first ? "1" : "0"} onChange={(e) => set({ day_first: e.target.value === "1" })}>
              <option value="1">Day first (DD/MM/YYYY)</option><option value="0">Month first (MM/DD/YYYY)</option>
            </NativeSelect>
          </Field>
          <Field label="Decimal separator" htmlFor="dsep">
            <NativeSelect id="dsep" value={value.decimal_separator} onChange={(e) => set({ decimal_separator: e.target.value as "." | "," })}>
              <option value=".">Point (1,234.56)</option><option value=",">Comma (1.234,56)</option>
            </NativeSelect>
          </Field>
          {sheetNames && sheetNames.length > 1 && (
            <Field label="Sheet" htmlFor="sheet">
              <NativeSelect id="sheet" value={value.sheet_name ?? ""} onChange={(e) => set({ sheet_name: e.target.value || null, header_row: null })}>
                <option value="">First sheet with data</option>
                {sheetNames.map((s) => <option key={s}>{s}</option>)}
              </NativeSelect>
            </Field>
          )}
          <Field label="Header row number" htmlFor="hrow" hint="Blank = detect automatically">
            <Input id="hrow" inputMode="numeric" value={value.header_row === null ? "" : String(value.header_row + 1)}
              onChange={(e) => { const n = Number.parseInt(e.target.value, 10); set({ header_row: Number.isFinite(n) && n > 0 ? n - 1 : null }); }} />
          </Field>
          <Field label="Skip rows containing (one pattern per line)" htmlFor="skip" className="md:col-span-3"
            hint="Rows matching these are kept as 'skipped' with the reason, never deleted. Regular expressions, case-insensitive.">
            <textarea id="skip" className="min-h-20 w-full rounded-md border border-input bg-card px-3 py-2 font-mono text-xs"
              value={value.skip_row_patterns.join("\n")} onChange={(e) => set({ skip_row_patterns: e.target.value.split("\n").filter((x) => x.trim()) })} />
          </Field>
        </div>
      </details>

      <div className={cn("flex items-start gap-2 rounded-md px-3 py-2 text-sm", problems.length ? "bg-warning-bg text-warning" : "bg-success-bg text-success")} role="status">
        {problems.length ? <CircleAlert className="mt-0.5 size-4 shrink-0" /> : <CheckCircle2 className="mt-0.5 size-4 shrink-0" />}
        <div>{problems.length ? <ul className="list-disc pl-4">{problems.map((p) => <li key={p}>{p}</li>)}</ul> : "All required fields are mapped."}</div>
      </div>

      {preview && preview.length > 0 && (
        <div>
          <p className="mb-2 text-sm font-medium">File preview (first {preview.length} rows after the header)</p>
          <div className="max-h-80 overflow-auto rounded-md border border-border">
            <Table>
              <THead><tr>{headers.map((h) => (
                <TH key={h} className="whitespace-nowrap normal-case">
                  <div>{h}</div>
                  {mappedCols.get(h) ? <Badge tone="success" className="mt-1">{schema.fields.find((f) => f.name === mappedCols.get(h))?.label}</Badge>
                    : <Badge className="mt-1">unmapped</Badge>}
                </TH>))}</tr></THead>
              <TBody>{preview.map((r, i) => (
                <tr key={i}>{headers.map((h, j) => <TD key={h} className={cn("whitespace-nowrap py-1.5 text-xs", !mappedCols.get(h) && "text-muted-foreground")}>{r[j]}</TD>)}</tr>
              ))}</TBody>
            </Table>
          </div>
        </div>
      )}
    </fieldset>
  );
}

function splitList(s: string) {
  return s.split(",").map((x) => x.trim()).filter(Boolean);
}
