import { bankReconciliationUi } from "./bank-reconciliation/manifest";
import { financialAnalystUi } from "./financial-analyst/manifest";
import { financialReportingUi } from "./financial-reporting/manifest";
import type { AgentUiManifest } from "./types";

/** Frontend agent registry. Add a new agent's UI manifest here. */
export const AGENT_UIS: AgentUiManifest[] = [bankReconciliationUi, financialReportingUi, financialAnalystUi];

export function agentUi(code: string): AgentUiManifest | undefined {
  return AGENT_UIS.find((a) => a.code === code || a.slug === code);
}
