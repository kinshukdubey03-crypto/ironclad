import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useJobs, useRepositories, useRetentionHistory, queryKeys } from "../api/hooks";
import type { Job, RetentionOperation, RetentionPreview } from "../api/types";
import {
  Badge,
  Banner,
  Button,
  Card,
  ErrorPanel,
  Field,
  Loading,
  Table,
  formatBytes,
  formatDate,
} from "../components/ui";

const KEEP_FIELDS = [
  ["keep_last", "Keep last"],
  ["keep_hourly", "Keep hourly"],
  ["keep_daily", "Keep daily"],
  ["keep_weekly", "Keep weekly"],
  ["keep_monthly", "Keep monthly"],
  ["keep_yearly", "Keep yearly"],
] as const;

export default function Retention() {
  const jobs = useJobs();
  const repos = useRepositories();
  const history = useRetentionHistory();
  const queryClient = useQueryClient();
  const [jobId, setJobId] = useState("");
  const [policy, setPolicy] = useState<Record<string, string>>({});
  const [keepWithin, setKeepWithin] = useState("");
  const [prune, setPrune] = useState(false);
  const [preview, setPreview] = useState<RetentionPreview | null>(null);
  const [applied, setApplied] = useState<RetentionOperation | null>(null);

  const job: Job | undefined = (jobs.data ?? []).find((item) => item.id === jobId);
  const activeJob = job ?? jobs.data?.[0];
  const activeRepo = activeJob?.repository_id ?? "";

  const policyPayload = () => {
    const payload: Record<string, number | string> = {};
    for (const [key] of KEEP_FIELDS) {
      const raw = policy[key];
      if (raw && Number(raw) > 0) payload[key] = Number(raw);
    }
    if (keepWithin) payload.keep_within = keepWithin;
    return payload;
  };

  const previewMutation = useMutation({
    mutationFn: () =>
      api<RetentionPreview>("/retention/preview", {
        method: "POST",
        body: { repository_id: activeRepo, job_id: activeJob?.id, policy: policyPayload(), prune },
      }),
    onSuccess: (data) => {
      setPreview(data);
      setApplied(null);
    },
  });

  const applyMutation = useMutation({
    mutationFn: () =>
      api<Record<string, unknown>>("/retention/apply", {
        method: "POST",
        body: {
          repository_id: activeRepo,
          job_id: activeJob?.id,
          policy: policyPayload(),
          prune,
          preview_token: preview?.preview_token,
          confirm: true,
        },
      }),
    onSuccess: () => {
      setPreview(null);
      queryClient.invalidateQueries({ queryKey: queryKeys.retention });
      queryClient.invalidateQueries({ queryKey: queryKeys.overview });
    },
  });

  if (jobs.isLoading || repos.isLoading) return <Loading label="Loading retention" />;
  if (jobs.error) return <ErrorPanel error={jobs.error} />;

  const repository = (repos.data ?? []).find((repo) => repo.id === activeRepo);

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Retention</h1>
          <p>
            A preview is mandatory. Retention is scoped by the job's restic tag and grouped by
            paths and tags, so snapshots of other jobs in the same repository cannot be removed.
            <code> prune</code> is a separate confirmed step.
          </p>
        </div>
      </div>

      {!jobs.data?.length && <Banner tone="warn">Create a backup job before configuring retention.</Banner>}

      <div className="grid cols-2">
        <Card title="Policy" subtitle={repository ? `Repository: ${repository.name}` : undefined}>
          <Field label="Job" htmlFor="ret-job">
            <select id="ret-job" value={activeJob?.id ?? ""} onChange={(event) => { setJobId(event.target.value); setPreview(null); }}>
              {(jobs.data ?? []).map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </Field>
          <div className="grid cols-2">
            {KEEP_FIELDS.map(([key, label]) => (
              <Field key={key} label={label} htmlFor={`ret-${key}`}>
                <input
                  id={`ret-${key}`}
                  type="number"
                  min={0}
                  value={policy[key] ?? ""}
                  onChange={(event) => { setPolicy({ ...policy, [key]: event.target.value }); setPreview(null); }}
                />
              </Field>
            ))}
          </div>
          <Field label="Keep within" htmlFor="ret-within" hint="restic duration such as 30d. Weeks are rejected; use 14d.">
            <input id="ret-within" type="text" value={keepWithin} onChange={(event) => { setKeepWithin(event.target.value); setPreview(null); }} placeholder="30d" />
          </Field>
          <label className="checkbox mb1">
            <input type="checkbox" checked={prune} onChange={(event) => { setPrune(event.target.checked); setPreview(null); }} />
            Run prune after forget (separate restic command)
          </label>
          <Button
            variant="primary"
            disabled={previewMutation.isPending || !activeJob}
            onClick={() => previewMutation.mutate()}
          >
            {previewMutation.isPending ? "Previewing…" : "Preview retention"}
          </Button>
          {previewMutation.isError && <div className="mt1"><ErrorPanel error={previewMutation.error} /></div>}
        </Card>

        <Card title="Preview" subtitle="Nothing is deleted until you apply">
          {!preview && <div className="empty">Generate a preview to see exactly which snapshots restic would remove.</div>}
          {preview && (
            <div className="stack">
              <div className="grid cols-3">
                <div><div className="stat-label">Kept</div><div className="stat-value">{preview.kept_count}</div></div>
                <div><div className="stat-label">Removed</div><div className="stat-value">{preview.removed_count}</div></div>
                <div><div className="stat-label">Prune</div><div className="stat-value">{preview.prune_requested ? "yes" : "no"}</div></div>
              </div>
              <Banner tone={preview.removed_count > 0 ? "warn" : "ok"}>
                {preview.outcome === "SUCCEEDED"
                  ? `Dry run completed with exit 0. Token expires ${formatDate(preview.expires_at)}.`
                  : `Dry run returned ${preview.outcome}. Do not apply until the cause is fixed.`}
              </Banner>
              {preview.removed_snapshot_ids.length > 0 && (
                <div>
                  <h3>Snapshots to remove</h3>
                  <ul className="mono small">
                    {preview.removed_snapshot_ids.map((id) => <li key={id}>{id}</li>)}
                  </ul>
                </div>
              )}
              {preview.removed_count === 0 && <p className="muted small">This policy removes nothing right now.</p>}
              <Button
                variant="danger"
                disabled={applyMutation.isPending || preview.outcome !== "SUCCEEDED"}
                onClick={() => applyMutation.mutate()}
              >
                {applyMutation.isPending ? "Applying…" : `Apply: remove ${preview.removed_count} snapshot(s)`}
              </Button>
              {applyMutation.isError && <ErrorPanel error={applyMutation.error} />}
              {applyMutation.isSuccess && (
                <Banner tone="ok">Retention applied. See history below.</Banner>
              )}
            </div>
          )}
          {applied && <div className="mt1"><Badge value={applied.status} /></div>}
        </Card>
      </div>

      <Card title="Retention history">
        {history.isLoading && <Loading label="Loading history" />}
        {history.error && <ErrorPanel error={history.error} />}
        <Table
          columns={[
            { key: "mode", label: "Mode" },
            { key: "status", label: "Status" },
            { key: "kept", label: "Kept", numeric: true },
            { key: "removed", label: "Removed", numeric: true },
            { key: "prune", label: "Prune" },
            { key: "reclaimed", label: "Reclaimed", numeric: true },
            { key: "started", label: "Started" },
          ]}
          rows={(history.data ?? []).map((operation) => ({
            key: operation.id,
            mode: operation.mode,
            status: <Badge value={operation.status} />,
            kept: operation.snapshots_kept_count ?? "—",
            removed: operation.snapshots_removed_count ?? "—",
            prune: operation.prune_requested ? "yes" : "no",
            reclaimed: operation.reclaimed_bytes === null ? "—" : formatBytes(operation.reclaimed_bytes),
            started: formatDate(operation.started_at),
          }))}
          empty="No retention operations yet."
        />
      </Card>
    </div>
  );
}
