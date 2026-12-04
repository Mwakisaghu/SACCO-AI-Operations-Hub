import { Construction } from "lucide-react";
import { EmptyState, PageHeader } from "@/components/common";
import { Card } from "@/components/ui";

/** Navigation target for modules delivered in later build phases. Clearly labelled; performs no actions. */
export function PlannedModulePage({ title, phase, description }: { title: string; phase: string; description: string }) {
  return (
    <>
      <PageHeader title={title} />
      <Card>
        <EmptyState icon={Construction} title={`Planned for ${phase}`}>{description}</EmptyState>
      </Card>
    </>
  );
}
