import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "../api/client";
import {
  useAudit,
  useDrills,
  useOverview,
  useRestores,
  useRetentionHistory,
  useVerifications,
} from "../api/hooks";
import {
  Badge,
  Button,
  Card,
  ErrorPanel,
  Field,
  Loading,
  Table,
  Tabs,
  formatBytes,
  formatDate,
} from "../components/ui";

export default function Activity() {
  const [tab, setTab] = useState("runs");
  const overview = useOverview();
  const verifications = useVerifications();
  const drills = useDrills();
  const restores = useRestores();
  const retention = useRetentionHistory();
  const audit = useAudit();
  const [kind, setKind] = useState("status");
  const [format, setFormat] = useState("json");
  const [ref, setRef] = useState("");

  const report = useMutation({
    mutationFn: () =>
      api<{ content: string; path: string }>("/reports/generate", {
        method: "POST",
        body: { kind, format, ref: ref || null },
      }),
  });

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Activity &amp; reports</h1>
          <p>
            Runs, checks, drills, restores and retention are recorded in SQLite. The audit stream is
            redacted before it is stored. Reports are generated from these rows, never from
            templates with invented values.
          </p>
        </div>
      </div>

      <Tabs
        tabs={[
          { id: "runs", label: "Runs" },
          { id: "verification", label: "Verification" },
          { id: "restores", label: "Restores" },
          { id: "retention", label: "Retention" },
          { id: "audit", label: "Audit" },
          { id: "reports", label: "Reports" },
        ]}
        active={tab}
        onChange={setTab}
      />

      {tab === "runs" && (
        <Card title="Recent runs">
          {overview.isLoading && <Loading />}
          {overview.error && <ErrorPanel error={overview.error} />}
          <Table
            columns={[
              { key: "job", label: "Job" },
              { key: "trigger", label: "Trigger" },
              { key: "status", label: "Status" },
              { key: "started", label: "Started" },
              { key: "snapshot", label: "Snapshot" },
              { key: "files", label: "Files", numeric: true },
              { key: "bytes", label: "Bytes", numeric: true },
            ]}
            rows={(overview.data?.recent_runs ?? []).map((run) => ({
              key: run.id,
              job: run.job_id.slice(0, 8),
              trigger: run.trigger,
              status: <Badge value={run.status} />,
              started: formatDate(run.started_at),
              snapshot: <span className="mono small">{run.snapshot_short_id ?? "—"}</span>,
              files: run.files_processed ?? "—",
              bytes: formatBytes(run.bytes_processed),
            }))}
            empty="No runs."
          />
        </Card>
      )}

      {tab === "verification" && (
        <div className="stack">
          <Card title="Checks">
            {verifications.isLoading && <Loading />}
            {verifications.error && <ErrorPanel error={verifications.error} />}
            <Table
              columns={[
                { key: "mode", label: "Mode" },
                { key: "status", label: "Status" },
                { key: "errors", label: "Errors", numeric: true },
                { key: "started", label: "Started" },
              ]}
              rows={(verifications.data ?? []).map((item) => ({
                key: item.id,
                mode: item.mode,
                status: <Badge value={item.status} />,
                errors: item.errors_found_count ?? "—",
                started: formatDate(item.started_at),
              }))}
              empty="No checks."
            />
          </Card>
          <Card title="Restore drills">
            {drills.isLoading && <Loading />}
            <Table
              columns={[
                { key: "status", label: "Status" },
                { key: "files", label: "Files", numeric: true },
                { key: "mismatches", label: "Mismatches", numeric: true },
                { key: "cleaned", label: "Temp cleaned" },
                { key: "started", label: "Started" },
              ]}
              rows={(drills.data ?? []).map((item) => ({
                key: item.id,
                status: <Badge value={item.status} />,
                files: item.files_checked ?? "—",
                mismatches: item.mismatches_count ?? "—",
                cleaned: item.temp_dir_cleaned ? "yes" : "no",
                started: formatDate(item.started_at),
              }))}
              empty="No drills."
            />
          </Card>
        </div>
      )}

      {tab === "restores" && (
        <Card title="Restore operations">
          {restores.isLoading && <Loading />}
          {restores.error && <ErrorPanel error={restores.error} />}
          <Table
            columns={[
              { key: "status", label: "Status" },
              { key: "target", label: "Target" },
              { key: "files", label: "Files", numeric: true },
              { key: "verified", label: "Verified" },
              { key: "started", label: "Started" },
            ]}
            rows={(restores.data ?? []).map((item) => ({
              key: item.id,
              status: <Badge value={item.status} />,
              target: <span className="mono small truncate">{item.target_path}</span>,
              files: item.files_restored ?? "—",
              verified: item.verification_passed === null ? "—" : item.verification_passed ? "yes" : "no",
              started: formatDate(item.started_at),
            }))}
            empty="No restores."
          />
        </Card>
      )}

      {tab === "retention" && (
        <Card title="Retention operations">
          {retention.isLoading && <Loading />}
          {retention.error && <ErrorPanel error={retention.error} />}
          <Table
            columns={[
              { key: "mode", label: "Mode" },
              { key: "status", label: "Status" },
              { key: "removed", label: "Removed", numeric: true },
              { key: "started", label: "Started" },
            ]}
            rows={(retention.data ?? []).map((item) => ({
              key: item.id,
              mode: item.mode,
              status: <Badge value={item.status} />,
              removed: item.snapshots_removed_count ?? "—",
              started: formatDate(item.started_at),
            }))}
            empty="No retention operations."
          />
        </Card>
      )}

      {tab === "audit" && (
        <Card title="Audit trail" subtitle="Redacted at write time">
          {audit.isLoading && <Loading />}
          {audit.error && <ErrorPanel error={audit.error} />}
          <Table
            columns={[
              { key: "time", label: "Time" },
              { key: "actor", label: "Actor" },
              { key: "action", label: "Action" },
              { key: "outcome", label: "Outcome" },
              { key: "resource", label: "Resource" },
            ]}
            rows={(audit.data ?? []).map((event) => ({
              key: event.id,
              time: formatDate(event.created_at),
              actor: event.actor,
              action: <span className="mono small">{event.action}</span>,
              outcome: <Badge value={event.outcome} />,
              resource: <span className="small muted">{event.resource_type}:{event.resource_id ?? "—"}</span>,
            }))}
            empty="No audit events."
          />
        </Card>
      )}

      {tab === "reports" && (
        <Card title="Generate report">
          <div className="grid cols-3">
            <Field label="Report kind" htmlFor="rep-kind">
              <select id="rep-kind" value={kind} onChange={(event) => setKind(event.target.value)}>
                <option value="status">status</option>
                <option value="audit">audit</option>
                <option value="recovery">recovery</option>
              </select>
            </Field>
            <Field label="Format" htmlFor="rep-format">
              <select id="rep-format" value={format} onChange={(event) => setFormat(event.target.value)}>
                <option value="json">json</option>
                <option value="md">markdown</option>
                <option value="html">html</option>
              </select>
            </Field>
            <Field label="Recovery operation id" htmlFor="rep-ref" hint="Required only for recovery reports.">
              <input id="rep-ref" type="text" value={ref} onChange={(event) => setRef(event.target.value)} />
            </Field>
          </div>
          <Button variant="primary" onClick={() => report.mutate()} disabled={report.isPending}>
            {report.isPending ? "Generating…" : "Generate"}
          </Button>
          {report.isError && <div className="mt1"><ErrorPanel error={report.error} /></div>}
          {report.data && (
            <div className="mt1">
              <p className="small muted">Written to {report.data.path}</p>
              <pre className="log">{report.data.content.slice(0, 6000)}</pre>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
