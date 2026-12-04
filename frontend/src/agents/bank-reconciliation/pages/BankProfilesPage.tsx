import { useQuery } from "@tanstack/react-query";
import { ErrorState, PageHeader } from "@/components/common";
import { Alert, Badge, Card, CardContent, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import type { BankProfile } from "@/lib/types";
import { BR_API } from "../api";

export function BankProfilesPage() {
  const q = useQuery({ queryKey: ["bank-profiles"], queryFn: () => api.get<BankProfile[]>(`${BR_API}/bank-profiles`) });
  return (
    <>
      <PageHeader title="Bank Profiles"
        description="Versioned import rules per bank: expected formats, how the bank is recognised in a file, and date conventions. Column layouts are mapped in the Mapping Studio and reused automatically." />
      <Alert tone="warning" title="Profiles are unverified until tested with real statements" className="mb-6">
        No real NCBA, KCB, Co-operative Bank or Equity Bank statement samples were available, so these profiles define no bank-specific
        column layouts. Imports are accepted only when the balance checks prove the file was read completely and correctly.
      </Alert>
      {q.isLoading ? <Spinner /> : q.isError ? <ErrorState error={q.error} /> : (
        <div className="grid gap-4 md:grid-cols-2">
          {q.data?.map((p) => (
            <Card key={p.code}>
              <CardContent className="space-y-3 py-5">
                <div className="flex items-start justify-between gap-2">
                  <div><h2 className="text-base font-semibold">{p.name}</h2><p className="text-xs text-muted-foreground">Profile {p.code} · version {p.version}</p></div>
                  <Badge tone={p.validation_status === "verified" ? "success" : p.validation_status === "unverified" ? "warning" : "neutral"}>{p.validation_status}</Badge>
                </div>
                <div className="flex flex-wrap gap-1">{p.formats.map((f) => <Badge key={f}>{f.toUpperCase()}</Badge>)}</div>
                <p className="text-sm text-muted-foreground">{p.notes}</p>
                {(p.bic_codes.length > 0 || p.name_patterns.length > 0) && (
                  <p className="text-xs text-muted-foreground">
                    Recognised by: {[...p.bic_codes.map((b) => `BIC ${b} (unconfirmed)`), ...p.name_patterns.map((n) => `name /${n}/`)].join(" · ")}
                  </p>
                )}
                {p.verified_on && <p className="text-xs text-success">Verified {p.verified_on} with {p.verified_with}</p>}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
