import { CheckCircle2, CircleAlert, Info, TriangleAlert } from "lucide-react";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui";
import type { ImportDetail, ValidationCheck } from "@/lib/types";
import { cn } from "@/lib/utils";

const ICON = { error: CircleAlert, warning: TriangleAlert, info: Info, passed: CheckCircle2 };
const TONE = { error: "text-destructive", warning: "text-warning", info: "text-info", passed: "text-success" };

export function ValidationReport({ report, onShowRows }: {
  report: NonNullable<ImportDetail["report"]>; onShowRows?: (rows: number[]) => void;
}) {
  const s = report.summary;
  const groups: [ValidationCheck["level"], string][] = [["error", "Errors"], ["warning", "Warnings"], ["info", "Information"], ["passed", "Passed checks"]];
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Validation report</CardTitle>
          {report.blocking ? <Badge tone="danger">Cannot be accepted yet</Badge> : <Badge tone="success">Ready to accept</Badge>}
        </div>
        <div className="mt-2 flex flex-wrap gap-2 text-xs">
          <Badge>{s.total_rows} rows read</Badge>
          <Badge tone="success">{s.valid} valid</Badge>
          <Badge tone="warning">{s.warning} with warnings</Badge>
          <Badge tone="danger">{s.rejected} rejected</Badge>
          <Badge>{s.skipped} skipped</Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-5">
        {report.blocking && (
          <p className="text-sm text-muted-foreground">
            Errors or rejected rows mean the file is incomplete or was not read correctly. Fix the source file or the mapping and validate again.
            Rejected and skipped rows are kept with their reasons.
          </p>
        )}
        {groups.map(([level, title]) => {
          const items = report.checks.filter((c) => c.level === level);
          if (!items.length) return null;
          return (
            <section key={level} aria-label={title}>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{title} ({items.length})</h3>
              <ul className="divide-y divide-border rounded-md border border-border">
                {items.map((c) => {
                  const Icon = ICON[c.level];
                  return (
                    <li key={c.check} className="flex gap-3 px-3 py-2.5">
                      <Icon className={cn("mt-0.5 size-4 shrink-0", TONE[c.level])} aria-hidden />
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium">{c.title}</p>
                        {c.level !== "passed" && <p className="text-sm text-muted-foreground">{c.message}</p>}
                        {c.rows.length > 0 && (
                          <p className="mt-1 text-xs text-muted-foreground">
                            Rows {c.rows.slice(0, 15).join(", ")}{c.count > 15 ? ` and ${c.count - 15} more` : ""}
                            {onShowRows && <button className="ml-2 text-primary hover:underline" onClick={() => onShowRows(c.rows)}>Show</button>}
                          </p>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </section>
          );
        })}
      </CardContent>
    </Card>
  );
}
