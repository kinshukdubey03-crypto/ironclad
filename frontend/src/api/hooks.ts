import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import type {
  AuditEvent,
  Capabilities,
  DoctorResult,
  Drill,
  Finding,
  IntelligencePayload,
  Job,
  Notification,
  Overview,
  Repository,
  RestoreOperation,
  RetentionOperation,
  Run,
  Schedule,
  SettingsPayload,
  Snapshot,
  StorageRepo,
  Verification,
} from "./types";

export const queryKeys = {
  me: ["me"] as const,
  overview: ["overview"] as const,
  repos: ["repos"] as const,
  jobs: ["jobs"] as const,
  runs: (jobId: string) => ["runs", jobId] as const,
  run: (runId: string) => ["run", runId] as const,
  snapshots: (repoId: string, jobId: string | null) => ["snapshots", repoId, jobId] as const,
  verifications: ["verifications"] as const,
  drills: ["drills"] as const,
  restores: ["restores"] as const,
  schedules: ["schedules"] as const,
  retention: ["retention"] as const,
  findings: ["findings"] as const,
  notifications: ["notifications"] as const,
  storage: ["storage"] as const,
  intelligence: ["intelligence"] as const,
  doctor: ["doctor"] as const,
  capabilities: ["capabilities"] as const,
  audit: ["audit"] as const,
  settings: ["settings"] as const,
};

export function useMe() {
  return useQuery({
    queryKey: queryKeys.me,
    queryFn: () =>
      api<{ authenticated: boolean; via: string; csrf_token: string | null; actor: string; expires_at: number | null }>(
        "/auth/me",
      ),
    retry: false,
  });
}

export function useOverview() {
  return useQuery({ queryKey: queryKeys.overview, queryFn: () => api<Overview>("/overview"), refetchInterval: 30_000 });
}

export function useRepositories() {
  return useQuery({ queryKey: queryKeys.repos, queryFn: () => api<Repository[]>("/repositories") });
}

export function useJobs() {
  return useQuery({ queryKey: queryKeys.jobs, queryFn: () => api<Job[]>("/jobs") });
}

export function useRuns(jobId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.runs(jobId ?? "none"),
    queryFn: () => api<Run[]>(`/jobs/${jobId}/runs`),
    enabled: Boolean(jobId),
  });
}

export function useRun(runId: string | null) {
  return useQuery({
    queryKey: queryKeys.run(runId ?? "none"),
    queryFn: () => api<Run>(`/runs/${runId}`),
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status && status !== "QUEUED" && status !== "RUNNING" ? false : 1500;
    },
  });
}

export function useSnapshots(repoId: string | null, jobId: string | null = null) {
  return useQuery({
    queryKey: queryKeys.snapshots(repoId ?? "none", jobId),
    queryFn: () => {
      const params = new URLSearchParams({ repository_id: repoId ?? "" });
      if (jobId) params.set("job_id", jobId);
      return api<Snapshot[]>(`/snapshots?${params.toString()}`);
    },
    enabled: Boolean(repoId),
  });
}

export function useVerifications() {
  return useQuery({ queryKey: queryKeys.verifications, queryFn: () => api<Verification[]>("/verifications") });
}

export function useDrills() {
  return useQuery({ queryKey: queryKeys.drills, queryFn: () => api<Drill[]>("/restore-tests") });
}

export function useRestores() {
  return useQuery({ queryKey: queryKeys.restores, queryFn: () => api<RestoreOperation[]>("/restores") });
}

export function useSchedules() {
  return useQuery({ queryKey: queryKeys.schedules, queryFn: () => api<Schedule[]>("/schedules") });
}

export function useRetentionHistory() {
  return useQuery({
    queryKey: queryKeys.retention,
    queryFn: () => api<RetentionOperation[]>("/retention/history"),
  });
}

export function useFindings() {
  return useQuery({ queryKey: queryKeys.findings, queryFn: () => api<Finding[]>("/findings") });
}

export function useNotifications() {
  return useQuery({ queryKey: queryKeys.notifications, queryFn: () => api<Notification[]>("/notifications") });
}

export function useStorage() {
  return useQuery({ queryKey: queryKeys.storage, queryFn: () => api<StorageRepo[]>("/storage") });
}

export function useIntelligence() {
  return useQuery({
    queryKey: queryKeys.intelligence,
    queryFn: () => api<IntelligencePayload>("/intelligence/rpo-rto"),
  });
}

export function useDoctor() {
  return useQuery({ queryKey: queryKeys.doctor, queryFn: () => api<DoctorResult>("/system/doctor") });
}

export function useCapabilities() {
  return useQuery({ queryKey: queryKeys.capabilities, queryFn: () => api<Capabilities>("/system/capabilities") });
}

export function useAudit() {
  return useQuery({ queryKey: queryKeys.audit, queryFn: () => api<AuditEvent[]>("/audit?limit=100") });
}

export function useSettings() {
  return useQuery({ queryKey: queryKeys.settings, queryFn: () => api<SettingsPayload>("/settings") });
}
