import { useQuery } from "@tanstack/react-query";
import { ErrorState, PageHeader } from "@/components/common";
import { Card, CardContent, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { FR_API } from "../api";
import { ReportList } from "../components/ReportsPanel";
import type { FrReport } from "../types";

export function FrReportsPage() {
  const q = useQuery({ queryKey: ["fr-reports", "all"], queryFn: () => api.get<FrReport[]>(`${FR_API}/reports`) });
  return (
    <div className="space-y-5">
      <PageHeader title="Reports and exports" description="Every generated Excel and PDF report, kept unchanged with its checksum. Generate new reports from a run's Reports tab." />
      <Card><CardContent className="pt-4">{q.isLoading ? <Spinner /> : q.isError ? <ErrorState error={q.error} /> : <ReportList items={q.data ?? []} />}</CardContent></Card>
    </div>);
}
