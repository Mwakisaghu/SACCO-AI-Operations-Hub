import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { type AiAnalysis, type AiStatus, PERM } from "@/lib/types";

/** Shared AI hooks. AI answers are assistance only: nothing here changes business data. */
export function useAiStatus() {
  const { can } = useAuth();
  const allowed = can(PERM.AI_USE);
  const status = useQuery({ queryKey: ["ai-status"], queryFn: () => api.get<AiStatus>("/api/v1/ai/status"), enabled: allowed,
    staleTime: 60_000 });
  return { allowed, status };
}

export function aiHistoryKey(subjectType: string, subjectId: string, task?: string, threadId?: string | null) {
  return ["ai-analyses", subjectType, subjectId, task ?? null, threadId ?? null];
}

export function useAiHistory<T>(subjectType: string, subjectId: string, task?: string, threadId?: string | null, enabled = true) {
  const params = new URLSearchParams({ subject_type: subjectType, subject_id: subjectId });
  if (task) params.set("task", task);
  if (threadId) params.set("thread_id", threadId);
  return useQuery({
    queryKey: aiHistoryKey(subjectType, subjectId, task, threadId),
    queryFn: () => api.get<AiAnalysis<T>[]>(`/api/v1/ai/analyses?${params.toString()}`),
    enabled,
  });
}

/** Runs an agent AI task; refreshes that subject's AI history afterwards. */
export function useRunAiTask(agent: string, subjectType: string, subjectId: string) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState(false);   // a 422 is an expected outcome (for example nothing to analyse)
  const run = async <T,>(task: string, extra: { question?: string; thread_id?: string | null } = {}) => {
    setBusy(task); setError(null); setNotice(false);
    try {
      const r = await api.post<AiAnalysis<T>>(`/api/v1/ai/tasks/${agent}/${task}`, { subject_id: subjectId, ...extra });
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["ai-analyses", subjectType, subjectId] }),
        qc.invalidateQueries({ queryKey: ["ai-threads", subjectType, subjectId] }),
        qc.invalidateQueries({ queryKey: ["ai-status"] }),
      ]);
      return r;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "AI assistance failed");
      setNotice(e instanceof ApiError && e.status === 422);
      return null;
    } finally { setBusy(null); }
  };
  return { run, busy, error, errorTone: (notice ? "info" : "danger") as "info" | "danger", clearError: () => setError(null) };
}
