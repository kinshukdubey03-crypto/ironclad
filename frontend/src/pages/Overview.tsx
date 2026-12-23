import { Link } from "react-router-dom";
import { useOverview } from "../api/hooks";
import {
  Badge,
  Banner,
  Card,
  ErrorPanel,
  Loading,
  Progress,
  Stat,
  Table,
  formatBytes,
  formatDate,
} from "../components/ui";

export default function Overview() {
  const { data, error, isLoading, refetch } = useOverview();

  if (isLoading) return <Loading label="Loading overview" />;
  if (error) return <ErrorPanel error={error} />;
  if (!data) return <div className="empty">No overview data.</div>;

  const readiness = data.readiness;
  const assurance = data.assurance_breakdown;
  const totalJobs = Object.values(assurance).reduce((sum, value) => sum + value, 0) || 1;
  const storagePressure = data.storage.map((repo) => ({
    name: repo.name,
    pct: repo.capacity.free_pct ?? null,
    detail: repo.detail,
    available: repo.available,
    sentinelMissing: repo.sentinel_required && repo.sentinel_present === false,
  }));

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Recovery posture</h1>
          <p>
            A job counts as recoverable only after a passing repository check or restore drill.
            Nothing on this page is estimated when it can be measured.
          </p>
        </div>
        <button className="btn" onClick={() => void refetch()}>
          Refresh
        </button>
      </div>

      <Banner tone={readiness.posture === "HEALTHY" ? "ok" : readiness.posture === "CRITICAL" ? "crit" : "warn"}>
        <strong>Posture: {readiness.posture}</strong>
        <span>
          {readiness.critical_findings} critical and {readiness.warning_findings} warning findings
          across {readiness.jobs_total} jobs. {readiness.note}
        </span>
      </Banner>

      <div className="grid cols-4">
        <Stat label="Jobs" value={readiness.jobs_total} note={`${readiness.jobs_enabled} enabled`} />
        <Stat
          label="Verified recoverable"
          value={readiness.jobs_verified_recoverable}
          note="passed check or drill"
        />
        <Stat label="Partial backups" value={readiness.jobs_partial} note="exit code 3 snapshots" />
        <Stat label="Never backed up" value={readiness.jobs_never_backed_up} note="no full success yet" />
      </div>

      <div className="grid cols-2">
        <Card title="Assurance ladder" subtitle="Distribution across configured jobs">
          <div className="stack">
            {Object.entries(assurance).map(([level, count]) => (
              <div key={level}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <span className="small">{level.replaceAll("_", " ").toLowerCase()}</span>
                  <span className="mono small">{count}</span>
                </div>
                <Progress
                  value={(count / totalJobs) * 100}
                  tone={level === "RESTORE_DRILL_PASSED" ? "ok" : level.includes("FAILED") ? "crit" : "warn"}
                />
              </div>
            ))}
          </div>
        </Card>

        <Card title="Storage pressure" subtitle="Free space and mount state for each repository">
          {storagePressure.length === 0 ? (
            <div className="empty">No repositories yet. Add one on the Repositories page.</div>
          ) : (
            <Table
              columns={[
                { key: "name", label: "Repository" },
                { key: "free", label: "Free", numeric: true },
                { key: "state", label: "State" },
              ]}
              rows={storagePressure.map((repo) => ({
                id: repo.name,
                name: repo.name,
                free: repo.pct === null ? "unknown" : `${repo.pct.toFixed(1)}%`,
                state: (
                  <span className="row">
                    <Badge value={repo.available ? "AVAILABLE" : "OFFLINE"} />
                    {repo.sentinelMissing && <span className="badge warn">sentinel missing</span>}
                  </span>
                ),
              }))}
              empty="No repositories."
            />
          )}
        </Card>
      </div>

      <Card
        title="Active alerts"
        subtitle="Health findings are deduplicated and stay until resolved"
        actions={<Link className="btn small" to="/verification">Open verification</Link>}
      >
        <Table
          columns={[
            { key: "severity", label: "Severity" },
            { key: "rule", label: "Rule" },
            { key: "title", label: "Finding" },
            { key: "action", label: "Recommended action" },
          ]}
          rows={data.alerts.map((alert) => ({
            id: alert.id,
            severity: <Badge value={alert.severity} />,
            rule: <span className="mono">{alert.rule_id}</span>,
            title: alert.title,
            action: <span className="muted small">{alert.recommended_action}</span>,
          }))}
          empty="No active findings. The last evaluation found no problems."
        />
      </Card>

      <Card
        title="Recent runs"
        subtitle="Manual, scheduled and CLI triggers"
        actions={<Link className="btn small" to="/jobs">All jobs</Link>}
      >
        <Table
          columns={[
            { key: "job", label: "Job" },
            { key: "status", label: "Status" },
            { key: "started", label: "Started" },
            { key: "snapshot", label: "Snapshot" },
            { key: "files", label: "Files", numeric: true },
            { key: "bytes", label: "Processed", numeric: true },
          ]}
          rows={data.recent_runs.map((run) => ({
            id: run.id,
            job: <Link to={`/jobs?job=${run.job_id}`}>{run.job_id.slice(0, 8)}</Link>,
            status: <Badge value={run.status} />,
            started: formatDate(run.started_at),
            snapshot: <span className="mono">{run.snapshot_short_id ?? "—"}</span>,
            files: run.files_processed ?? "—",
            bytes: formatBytes(run.bytes_processed),
          }))}
          empty="No runs recorded yet."
        />
      </Card>

      <div className="grid cols-2">
        <Card title="Backup jobs" subtitle="Last full success and schedule sync state">
          <Table
            columns={[
              { key: "name", label: "Job" },
              { key: "assurance", label: "Assurance" },
              { key: "last", label: "Last full success" },
            ]}
            rows={data.jobs.map((job) => ({
              id: job.id,
              name: <Link to={`/jobs?job=${job.id}`}>{job.name}</Link>,
              assurance: <Badge value={job.verification_state} />,
              last: formatDate(job.last_full_success_at),
            }))}
            empty="No jobs yet."
          />
        </Card>
        <Card title="Repositories" subtitle="Live availability state">
          <Table
            columns={[
              { key: "name", label: "Name" },
              { key: "state", label: "State" },
              { key: "snapshots", label: "Snapshots", numeric: true },
            ]}
            rows={data.repositories.map((repo) => ({
              id: repo.id,
              name: repo.name,
              state: <Badge value={repo.availability_state} />,
              snapshots: repo.snapshot_count ?? "—",
            }))}
            empty="No repositories yet."
          />
        </Card>
      </div>
    </div>
  );
}
