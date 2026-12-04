import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { useAuth } from "./auth";
import type { AgentInfo } from "./types";

/** Operations Centre catalogue for the current organisation (enabled + permitted flags from the server). */
export function useAgents() {
  const { membership } = useAuth();
  return useQuery({
    queryKey: ["agents", membership?.organisation_id],
    queryFn: () => api.get<AgentInfo[]>("/api/v1/agents"),
    enabled: !!membership,
    staleTime: 60_000,
  });
}
