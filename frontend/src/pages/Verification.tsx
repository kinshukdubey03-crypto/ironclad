import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useDrills, useJobs, useRepositories, useSnapshots, useVerifications, queryKeys } from "../api/hooks";
import type { Drill, Verification as VerificationType } from "../api/types";
import {
  Badge,
  Banner,
  Button,
  Card,
  ErrorPanel,
  Field,
  Loading,
  Table,
  formatDate,
  formatDuration,
} from "../components/ui";

export default function Verification() {
  const repos = useRepositories();
  const jobs = useJobs();
  const checks = useVerifications();
  const drills = useDrills();
  const queryClient = useQueryClient();
  const [repoId, setRepoId] = useState("");
  const [jobId, setJobId] = useState("");
  const [mode, setMode] = useState("metadata");
  const [subset, setSubset] = useState("1/10");
  const [snapshotId, setSnapshotId] = useState("");

  const activeRepo = repoId || repos.data?.[0]?.id || "";
  const snapshots = useSnapshots(activeRepo || null, jobId || null);

  const verify = useMutation({
    mutationFn: () =>
      api<VerificationType>("/verifications", {
        method: "POST",
        body: {
          repository_id: activeRepo,
          job_id: jobId || null,
          mode,
          subset: mode === "read_data_subset" ? subset : null,
        },
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.verifications });
      queryClient.invalidateQueries({ queryKey: queryKeys.overview });
    },
  });

  const drill = useMutation({
    mutationFn: () =>
      api<Drill>("/restore-tests", {
        method: "POST",
        body: {
          repository_id: activeRepo,
          snapshot_id: snapshotId,
          job_id: jobId || null,
          comparison_mode: "restic_verify_only",
        },
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.drills });
      queryClient.invalidateQueries({ queryKey: queryKeys.overview });
    },
  });

  if (repos.isLoading) return <Loading label="Loading verification" />;
  if (repos.error) return <ErrorPanel error={repos.error} />;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Verification</h1>
          <p>
            Metadata checks verify structure. Read-data checks catch bitrot by reading pack
            contents. Restore drills restore into an isolated temporary directory, hash the files
            and delete the directory in a <code>finally</code> block.
          </p>
        </div>
      </div>

      <div className="grid cols-2">
        <Card title="Repository check" subtitle="Runs under an IRONCLAD repository lock">
          <Field label="Repository" htmlFor="v-repo">
            <select id="v-repo" value={activeRepo} onChange={(event) => setRepoId(event.target.value)}>
              {(repos.data ?? []).map((repo) => (
                <option key={repo.id} value={repo.id}>{repo.name}</option>
              ))}
            </select>
          </Field>
          <Field label="Job (optional)" htmlFor="v-job" hint="Records the check against a job's assurance state.">
            <select id="v-job" value={jobId} onChange={(event) => setJobId(event.target.value)}>
              <option value="">Whole repository</option>
              {(jobs.data ?? []).filter((job) => job.repository_id === activeRepo).map((job) => (
                <option key={job.id} value={job.id}>{job.name}</option>
              ))}
            </select>
          </Field>
          <div className="grid cols-2">
            <Field label="Mode" htmlFor="v-mode">
              <select id="v-mode" value={mode} onChange={(event) => setMode(event.target.value)}>
                <option value="metadata">metadata</option>
                <option value="read_data_subset">read-data subset</option>
                <option value="read_data_full">read-data full</option>
              </select>
            </Field>
            {mode === "read_data_subset" && (
              <Field label="Subset" htmlFor="v-subset" hint="Example: 1/10">
                <input id="v-subset" type="text" value={subset} onChange={(event) => setSubset(event.target.value)} />
              </Field>
            )}
          </div>
          <Button variant="primary" onClick={() => verify.mutate()} disabled={verify.isPending || !activeRepo}>
            {verify.isPending ? "Checking…" : "Run check"}
          </Button>
          {verify.isError && <div className="mt1"><ErrorPanel error={verify.error} /></div>}
          {verify.data && (
            <div className="mt1">
              <Banner tone={verify.data.status === "PASSED" ? "ok" : "crit"}>
                {verify.data.status} · {verify.data.errors_found_count ?? 0} errors ·{" "}
                {verify.data.broken_packs.length} broken packs
                {verify.data.suggest_repair_index && " · restic suggests repair index"}
              </Banner>
            </div>
          )}
        </Card>

        <Card title="Restore drill" subtitle="Proves the snapshot can actually be recovered">
          <Field label="Job (optional)" htmlFor="d-job">
            <select id="d-job" value={jobId} onChange={(event) => setJobId(event.target.value)}>
              <option value="">All snapshots in repository</option>
              {(jobs.data ?? []).filter((job) => job.repository_id === activeRepo).map((job) => (
                <option key={job.id} value={job.id}>{job.name}</option>
              ))}
            </select>
          </Field>
          <Field label="Snapshot" htmlFor="d-snap">
            <select id="d-snap" value={snapshotId} onChange={(event) => setSnapshotId(event.target.value)}>
              <option value="">Select a snapshot</option>
              {(snapshots.data ?? []).map((snapshot) => (
                <option key={snapshot.id} value={snapshot.id}>{snapshot.short_id} · {snapshot.assurance}</option>
              ))}
            </select>
          </Field>
          <Banner tone="info">
            Only <code>restic_verify_only</code> is selected here. To compare exact SHA-256
            manifests, use the API with a manifest, or the CLI restore-test.
          </Banner>
          <div className="mt1">
            <Button variant="primary" onClick={() => drill.mutate()} disabled={drill.isPending || !snapshotId}>
              {drill.isPending ? "Restoring to temp dir…" : "Run restore drill"}
            </Button>
          </div>
          {drill.isError && <div className="mt1"><ErrorPanel error={drill.error} /></div>}
          {drill.data && (
            <div className="mt1">
              <Banner tone={drill.data.status === "PASSED" ? "ok" : "crit"}>
                {drill.data.status} · {drill.data.files_checked ?? 0} files hashed ·{" "}
                {drill.data.mismatches_count ?? 0} mismatches · temp dir cleaned:{" "}
                {drill.data.temp_dir_cleaned ? "yes" : "no"}
              </Banner>
            </div>
          )}
        </Card>
      </div>

      <Card title="Check history">
        {checks.isLoading && <Loading label="Loading checks" />}
        {checks.error && <ErrorPanel error={checks.error} />}
        <Table
          columns={[
            { key: "status", label: "Status" },
            { key: "mode", label: "Mode" },
            { key: "errors", label: "Errors", numeric: true },
            { key: "duration", label: "Duration", numeric: true },
            { key: "started", label: "Started" },
          ]}
          rows={(checks.data ?? []).map((check) => ({
            key: check.id,
            status: <Badge value={check.status} />,
            mode: <span className="mono small">{check.mode}{check.subset_spec ? ` ${check.subset_spec}` : ""}</span>,
            errors: check.errors_found_count ?? "—",
            duration: formatDuration(check.duration_seconds),
            started: formatDate(check.started_at),
          }))}
          empty="No checks recorded."
        />
      </Card>

      <Card title="Drill history">
        {drills.isLoading && <Loading label="Loading drills" />}
        {drills.error && <ErrorPanel error={drills.error} />}
        <Table
          columns={[
            { key: "status", label: "Status" },
            { key: "snapshot", label: "Snapshot" },
            { key: "files", label: "Files", numeric: true },
            { key: "mismatches", label: "Mismatches", numeric: true },
            { key: "cleaned", label: "Temp cleaned" },
            { key: "started", label: "Started" },
          ]}
          rows={(drills.data ?? []).map((item) => ({
            key: item.id,
            status: <Badge value={item.status} />,
            snapshot: <span className="mono small">{item.snapshot_id.slice(0, 8)}</span>,
            files: item.files_checked ?? "—",
            mismatches: item.mismatches_count ?? "—",
            cleaned: item.temp_dir_cleaned ? "yes" : "no",
            started: formatDate(item.started_at),
          }))}
          empty="No restore drills recorded."
        />
      </Card>
    </div>
  );
}
