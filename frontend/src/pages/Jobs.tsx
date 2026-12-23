import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { useJobs, useRepositories, useRun, useRuns, queryKeys } from "../api/hooks";
import type { Job, Run } from "../api/types";
import {
  Badge,
  Banner,
  Button,
  Card,
  Drawer,
  ErrorPanel,
  Field,
  Loading,
  Modal,
  Table,
  formatBytes,
  formatDate,
  formatDuration,
} from "../components/ui";
import LogViewer from "../components/LogViewer";

export default function Jobs() {
  const [params] = useSearchParams();
  const jobs = useJobs();
  const repos = useRepositories();
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<string | null>(params.get("job"));
  const [showCreate, setShowCreate] = useState(false);
  const [logRun, setLogRun] = useState<string | null>(null);
  const [form, setForm] = useState({
    name: "",
    repository_id: "",
    source_paths: "",
    exclude_patterns: "",
    tags: "",
    schedule_kind: "manual",
    schedule_expr: "",
    rpo_hours: "",
  });
  const runs = useRuns(selected ?? undefined);
  const liveRun = useRun(logRun);

  useEffect(() => {
    if (!selected && jobs.data?.length) setSelected(jobs.data[0]?.id ?? null);
  }, [jobs.data, selected]);

  const create = useMutation({
    mutationFn: () =>
      api<Job>("/jobs", {
        method: "POST",
        body: {
          name: form.name,
          repository_id: form.repository_id,
          source_paths: form.source_paths.split("\n").map((p) => p.trim()).filter(Boolean),
          exclude_patterns: form.exclude_patterns.split("\n").map((p) => p.trim()).filter(Boolean),
          tags: form.tags.split(",").map((p) => p.trim()).filter(Boolean),
          schedule_kind: form.schedule_kind,
          schedule_expr: form.schedule_kind === "custom" ? form.schedule_expr : null,
          schedule_enabled: form.schedule_kind !== "manual",
          rpo_target_seconds: form.rpo_hours ? Number(form.rpo_hours) * 3600 : null,
        },
      }),
    onSuccess: (job) => {
      setShowCreate(false);
      setSelected(job.id);
      setForm({ ...form, name: "", source_paths: "", exclude_patterns: "", tags: "" });
      queryClient.invalidateQueries({ queryKey: queryKeys.jobs });
      queryClient.invalidateQueries({ queryKey: queryKeys.overview });
    },
  });

  const run = useMutation({
    mutationFn: (jobId: string) => api<Run>(`/jobs/${jobId}/run`, { method: "POST", body: { trigger: "manual" } }),
    onSuccess: (created) => {
      setLogRun(created.id);
      queryClient.invalidateQueries({ queryKey: queryKeys.runs(created.job_id) });
    },
  });

  const cancel = useMutation({
    mutationFn: (runId: string) => api<Run>(`/runs/${runId}/cancel`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries(),
  });

  const toggle = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      api<Job>(`/jobs/${id}/${enabled ? "disable" : "enable"}`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.jobs }),
  });

  const selectedJob = jobs.data?.find((job) => job.id === selected);

  if (jobs.isLoading || repos.isLoading) return <Loading label="Loading jobs" />;
  if (jobs.error) return <ErrorPanel error={jobs.error} />;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Backup jobs</h1>
          <p>
            Each job tags its snapshots with <code>ironclad-job:&lt;id&gt;</code> and groups by
            paths and tags, so retention for one job can never remove another job's snapshots.
          </p>
        </div>
        <Button variant="primary" onClick={() => setShowCreate(true)} disabled={!repos.data?.length}>
          New job
        </Button>
      </div>

      {!repos.data?.length && (
        <Banner tone="warn">Add a repository first. A job needs a target repository.</Banner>
      )}

      <div className="grid cols-2">
        <Card title="Jobs" subtitle="Select a job to see its runs">
          <Table
            columns={[
              { key: "name", label: "Name" },
              { key: "schedule", label: "Schedule" },
              { key: "assurance", label: "Assurance" },
              { key: "enabled", label: "Enabled" },
            ]}
            rows={(jobs.data ?? []).map((job) => ({
              id: job.id,
              name: (
                <button className="linkish" onClick={() => setSelected(job.id)}>
                  {job.name}
                </button>
              ),
              schedule: (
                <span className="small">
                  {job.schedule_kind}
                  {job.schedule_expr ? ` (${job.schedule_expr})` : ""}
                </span>
              ),
              assurance: <Badge value={job.verification_state} />,
              enabled: job.enabled ? "yes" : "no",
            }))}
            empty="No jobs yet."
          />
        </Card>

        <Card
          title={selectedJob ? selectedJob.name : "Job details"}
          subtitle={selectedJob ? `Repository ${selectedJob.repository_id.slice(0, 8)}` : undefined}
          actions={
            selectedJob ? (
              <>
                <Button
                  size="small"
                  variant="primary"
                  onClick={() => run.mutate(selectedJob.id)}
                  disabled={run.isPending}
                >
                  {run.isPending ? "Starting…" : "Run now"}
                </Button>
                <Button
                  size="small"
                  onClick={() => toggle.mutate({ id: selectedJob.id, enabled: selectedJob.enabled })}
                >
                  {selectedJob.enabled ? "Disable" : "Enable"}
                </Button>
              </>
            ) : undefined
          }
        >
          {!selectedJob && <div className="empty">Select a job.</div>}
          {selectedJob && (
            <div className="stack">
              <dl className="kv">
                <dt>Sources</dt>
                <dd className="mono small">{selectedJob.source_paths.join(", ")}</dd>
                <dt>Excludes</dt>
                <dd className="mono small">{selectedJob.exclude_patterns.join(", ") || "none"}</dd>
                <dt>Tags</dt>
                <dd className="mono small">{selectedJob.tags.join(", ") || "none"}</dd>
                <dt>Last full success</dt>
                <dd>{formatDate(selectedJob.last_full_success_at)}</dd>
                <dt>RPO target</dt>
                <dd>{selectedJob.rpo_target_seconds ? formatDuration(selectedJob.rpo_target_seconds) : "not set"}</dd>
              </dl>
              {run.isError && <ErrorPanel error={run.error} />}
              {cancel.isError && <ErrorPanel error={cancel.error} />}
              <h3 className="mt1">Recent runs</h3>
              {runs.isLoading && <Loading label="Loading runs" />}
              {runs.error && <ErrorPanel error={runs.error} />}
              <Table
                columns={[
                  { key: "status", label: "Status" },
                  { key: "started", label: "Started" },
                  { key: "files", label: "Files", numeric: true },
                  { key: "bytes", label: "Processed", numeric: true },
                  { key: "actions", label: "" },
                ]}
                rows={(runs.data ?? []).map((item) => ({
                  id: item.id,
                  status: <Badge value={item.status} />,
                  started: formatDate(item.started_at),
                  files: item.total_files_processed ?? "—",
                  bytes: formatBytes(item.total_bytes_processed),
                  actions: (
                    <span className="row">
                      <Button size="small" variant="ghost" onClick={() => setLogRun(item.id)}>
                        Logs
                      </Button>
                      {(item.status === "RUNNING" || item.status === "QUEUED") && (
                        <Button size="small" variant="danger" onClick={() => cancel.mutate(item.id)}>
                          Cancel
                        </Button>
                      )}
                    </span>
                  ),
                }))}
                empty="No runs yet for this job."
              />
            </div>
          )}
        </Card>
      </div>

      <Modal
        title="Create backup job"
        open={showCreate}
        onClose={() => setShowCreate(false)}
        footer={
          <>
            <Button variant="primary" onClick={() => create.mutate()} disabled={create.isPending || !form.name}>
              {create.isPending ? "Creating…" : "Create job"}
            </Button>
            <Button variant="ghost" onClick={() => setShowCreate(false)}>
              Cancel
            </Button>
          </>
        }
      >
        <form
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate();
          }}
        >
          <Field label="Name" htmlFor="job-name">
            <input id="job-name" type="text" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
          </Field>
          <Field label="Repository" htmlFor="job-repo">
            <select
              id="job-repo"
              value={form.repository_id}
              onChange={(e) => setForm({ ...form, repository_id: e.target.value })}
              required
            >
              <option value="">Select a repository</option>
              {(repos.data ?? []).map((repo) => (
                <option key={repo.id} value={repo.id}>
                  {repo.name} ({repo.availability_state})
                </option>
              ))}
            </select>
          </Field>
          <Field label="Source paths" htmlFor="job-paths" hint="One absolute path per line. Paths must exist.">
            <textarea id="job-paths" value={form.source_paths} onChange={(e) => setForm({ ...form, source_paths: e.target.value })} required />
          </Field>
          <Field label="Exclude patterns" htmlFor="job-excludes" hint="One restic pattern per line.">
            <textarea id="job-excludes" value={form.exclude_patterns} onChange={(e) => setForm({ ...form, exclude_patterns: e.target.value })} />
          </Field>
          <Field label="Tags" htmlFor="job-tags" hint="Comma separated. ironclad-job: is reserved.">
            <input id="job-tags" type="text" value={form.tags} onChange={(e) => setForm({ ...form, tags: e.target.value })} />
          </Field>
          <div className="grid cols-2">
            <Field label="Schedule" htmlFor="job-schedule">
              <select id="job-schedule" value={form.schedule_kind} onChange={(e) => setForm({ ...form, schedule_kind: e.target.value })}>
                <option value="manual">manual</option>
                <option value="hourly">hourly</option>
                <option value="daily">daily</option>
                <option value="weekly">weekly</option>
                <option value="custom">custom OnCalendar</option>
              </select>
            </Field>
            <Field label="RPO target (hours)" htmlFor="job-rpo">
              <input
                id="job-rpo"
                type="number"
                min={1}
                value={form.rpo_hours}
                onChange={(e) => setForm({ ...form, rpo_hours: e.target.value })}
              />
            </Field>
          </div>
          {form.schedule_kind === "custom" && (
            <Field label="OnCalendar expression" htmlFor="job-expr" hint="Example: *-*-* 02:30:00">
              <input id="job-expr" type="text" value={form.schedule_expr} onChange={(e) => setForm({ ...form, schedule_expr: e.target.value })} />
            </Field>
          )}
          {create.isError && <ErrorPanel error={create.error} />}
        </form>
      </Modal>

      <Drawer title="Run log" open={Boolean(logRun)} onClose={() => setLogRun(null)}>
        {liveRun.data && (
          <div className="row mb1">
            <Badge value={liveRun.data.status} />
            <span className="mono small">{liveRun.data.snapshot_short_id ?? "no snapshot yet"}</span>
          </div>
        )}
        {liveRun.data?.error_message && <Banner tone="crit">{liveRun.data.error_message}</Banner>}
        {logRun && <LogViewer runId={logRun} onFinished={() => queryClient.invalidateQueries()} />}
      </Drawer>
    </div>
  );
}
