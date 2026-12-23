import { useStorage } from "../api/hooks";
import {
  Badge,
  Banner,
  Card,
  ErrorPanel,
  Loading,
  Progress,
  Table,
  formatBytes,
} from "../components/ui";

export default function Storage() {
  const storage = useStorage();

  if (storage.isLoading) return <Loading label="Reading filesystem facts" />;
  if (storage.error) return <ErrorPanel error={storage.error} />;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Storage</h1>
          <p>
            Capacity and inode values come from <code>statvfs</code> on the repository filesystem.
            When a value cannot be read, it is shown as unknown instead of zero.
          </p>
        </div>
      </div>

      {(storage.data ?? []).length === 0 && <div className="empty">No repositories.</div>}

      <div className="grid cols-2">
        {(storage.data ?? []).map((repo) => {
          const freePct = repo.capacity.free_pct ?? null;
          const inodePct = repo.capacity.inodes_free_pct ?? null;
          const tone = freePct === null ? undefined : freePct < 5 ? "crit" : freePct < 15 ? "warn" : "ok";
          return (
            <Card key={repo.repository_id} title={repo.name} subtitle={repo.location}>
              <div className="row mb1">
                <Badge value={repo.available ? "AVAILABLE" : "OFFLINE"} />
                {repo.sentinel_required && (
                  <Badge
                    value={repo.sentinel_present ? "PASSED" : "FAILED"}
                    label={repo.sentinel_present ? "sentinel present" : "sentinel missing"}
                  />
                )}
                {repo.mount_point && <span className="badge muted">mount {repo.mount_point}</span>}
              </div>
              {repo.detail && <Banner tone="warn">{repo.detail}</Banner>}
              <div className="stack mt1">
                <div>
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <span className="small">Free space</span>
                    <span className="mono small">
                      {freePct === null ? "unknown" : `${freePct.toFixed(1)}%`} ·{" "}
                      {formatBytes(repo.capacity.free_bytes)} / {formatBytes(repo.capacity.total_bytes)}
                    </span>
                  </div>
                  <Progress value={freePct ?? 0} tone={tone} />
                </div>
                <div>
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <span className="small">Free inodes</span>
                    <span className="mono small">
                      {inodePct === null ? "unknown" : `${inodePct.toFixed(1)}%`} ·{" "}
                      {repo.capacity.inodes_free ?? "—"} / {repo.capacity.inodes_total ?? "—"}
                    </span>
                  </div>
                  <Progress value={inodePct ?? 0} tone={inodePct !== null && inodePct < 10 ? "warn" : "ok"} />
                </div>
              </div>
              <dl className="kv mt1">
                <dt>Snapshots</dt>
                <dd>{repo.snapshot_count ?? "unknown"}</dd>
                <dt>Compression ratio</dt>
                <dd>{repo.compression_ratio === null ? "not reported" : repo.compression_ratio.toFixed(2)}</dd>
              </dl>
            </Card>
          );
        })}
      </div>

      <Card title="Capacity summary">
        <Table
          columns={[
            { key: "name", label: "Repository" },
            { key: "total", label: "Total", numeric: true },
            { key: "used", label: "Used", numeric: true },
            { key: "free", label: "Free", numeric: true },
            { key: "inodes", label: "Free inodes", numeric: true },
          ]}
          rows={(storage.data ?? []).map((repo) => ({
            key: repo.repository_id,
            name: repo.name,
            total: formatBytes(repo.capacity.total_bytes),
            used: formatBytes(repo.capacity.used_bytes),
            free: formatBytes(repo.capacity.free_bytes),
            inodes: repo.capacity.inodes_free ?? "unknown",
          }))}
          empty="No repositories."
        />
      </Card>
    </div>
  );
}
