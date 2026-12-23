import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useJobs, useRepositories, useSnapshots } from "../api/hooks";
import type { LsEntry, Snapshot } from "../api/types";
import {
  Badge,
  Button,
  Card,
  Drawer,
  ErrorPanel,
  Field,
  Loading,
  Table,
  formatBytes,
  formatDate,
} from "../components/ui";

export default function Snapshots() {
  const repos = useRepositories();
  const jobs = useJobs();
  const [repoId, setRepoId] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string>("");
  const [browse, setBrowse] = useState<Snapshot | null>(null);
  const [path, setPath] = useState<string | null>(null);

  const activeRepo = repoId ?? repos.data?.[0]?.id ?? null;
  const snapshots = useSnapshots(activeRepo, jobId || null);

  const ls = useQuery({
    queryKey: ["ls", browse?.id, path],
    queryFn: () => {
      const params = new URLSearchParams({ repository_id: activeRepo ?? "" });
      if (path) params.set("path", path);
      return api<{ entries: LsEntry[]; truncated: boolean; total_seen: number }>(
        `/snapshots/${browse?.id}/ls?${params.toString()}`,
      );
    },
    enabled: Boolean(browse),
  });

  if (repos.isLoading) return <Loading label="Loading snapshots" />;
  if (repos.error) return <ErrorPanel error={repos.error} />;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Snapshots</h1>
          <p>
            Assurance comes from recorded checks and drills, not from the existence of a snapshot.
            Browse uses restic <code>ls --json</code> with a bounded page size.
          </p>
        </div>
        <Link className="btn" to="/restore">
          Open Restore Center
        </Link>
      </div>

      <Card title="Filters">
        <div className="grid cols-2">
          <Field label="Repository" htmlFor="snap-repo">
            <select
              id="snap-repo"
              value={activeRepo ?? ""}
              onChange={(e) => {
                setRepoId(e.target.value);
                setJobId("");
              }}
            >
              {(repos.data ?? []).map((repo) => (
                <option key={repo.id} value={repo.id}>
                  {repo.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Job" htmlFor="snap-job" hint="Filters by the per-job restic tag.">
            <select id="snap-job" value={jobId} onChange={(e) => setJobId(e.target.value)}>
              <option value="">All jobs in this repository</option>
              {(jobs.data ?? [])
                .filter((job) => job.repository_id === activeRepo)
                .map((job) => (
                  <option key={job.id} value={job.id}>
                    {job.name}
                  </option>
                ))}
            </select>
          </Field>
        </div>
      </Card>

      <Card title="Snapshot list">
        {snapshots.isLoading && <Loading label="Reading repository" />}
        {snapshots.error && <ErrorPanel error={snapshots.error} />}
        {snapshots.data && (
          <Table
            columns={[
              { key: "id", label: "Snapshot" },
              { key: "time", label: "Created" },
              { key: "assurance", label: "Assurance" },
              { key: "size", label: "Source size", numeric: true },
              { key: "paths", label: "Paths" },
              { key: "actions", label: "" },
            ]}
            rows={snapshots.data.map((snapshot) => ({
              key: snapshot.id,
              id: (
                <span className="mono" title={snapshot.id}>
                  {snapshot.short_id}
                </span>
              ),
              time: formatDate(snapshot.time),
              assurance: <Badge value={snapshot.assurance} />,
              size: formatBytes(snapshot.size_bytes),
              paths: <span className="small muted truncate">{snapshot.paths.join(", ")}</span>,
              actions: (
                <Button
                  size="small"
                  onClick={() => {
                    setBrowse(snapshot);
                    setPath(null);
                  }}
                >
                  Browse
                </Button>
              ),
            }))}
            empty="No snapshots in this repository yet."
          />
        )}
      </Card>

      <Drawer title={`Snapshot ${browse?.short_id ?? ""}`} open={Boolean(browse)} onClose={() => setBrowse(null)}>
        {browse && (
          <dl className="kv mb1">
            <dt>Full id</dt>
            <dd className="mono small">{browse.id}</dd>
            <dt>Created</dt>
            <dd>{formatDate(browse.time)}</dd>
            <dt>Host</dt>
            <dd>{browse.hostname}</dd>
            <dt>Tags</dt>
            <dd className="mono small">{browse.tags.join(", ") || "none"}</dd>
            <dt>Assurance</dt>
            <dd><Badge value={browse.assurance} /></dd>
          </dl>
        )}
        <div className="row mb1">
          {path && <Button size="small" variant="ghost" onClick={() => setPath(null)}>← root</Button>}
          <span className="mono small">{path ?? "/"}</span>
        </div>
        {ls.isLoading && <Loading label="Listing snapshot" />}
        {ls.error && <ErrorPanel error={ls.error} />}
        {ls.data && (
          <Table
            columns={[
              { key: "type", label: "Type" },
              { key: "name", label: "Name" },
              { key: "size", label: "Size", numeric: true },
              { key: "mtime", label: "Modified" },
            ]}
            rows={ls.data.entries.map((entry) => ({
              id: entry.path,
              type: entry.type,
              name:
                entry.type === "dir" ? (
                  <button className="linkish mono" onClick={() => setPath(entry.path)}>
                    {entry.name}
                  </button>
                ) : (
                  <span className="mono">{entry.name}</span>
                ),
              size: entry.type === "file" ? formatBytes(entry.size) : "—",
              mtime: formatDate(entry.mtime),
            }))}
            empty="Empty directory."
          />
        )}
        {ls.data?.truncated && <p className="faint small mt1">Listing truncated for safety.</p>}
      </Drawer>
    </div>
  );
}
