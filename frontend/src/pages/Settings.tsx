import { useCapabilities, useDoctor, useMe, useNotifications, useSettings } from "../api/hooks";
import {
  Badge,
  Banner,
  Card,
  ErrorPanel,
  Loading,
  Table,
  formatDate,
} from "../components/ui";

export default function Settings() {
  const settings = useSettings();
  const doctor = useDoctor();
  const caps = useCapabilities();
  const me = useMe();
  const notifications = useNotifications();

  if (settings.isLoading || doctor.isLoading) return <Loading label="Loading settings" />;
  if (settings.error) return <ErrorPanel error={settings.error} />;
  if (doctor.error) return <ErrorPanel error={doctor.error} />;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Settings</h1>
          <p>
            Server configuration comes from environment variables and credential files. Secret
            values are never stored in SQLite or exposed through this API.
          </p>
        </div>
      </div>

      <div className="grid cols-2">
        <Card title="Session">
          <dl className="kv">
            <dt>Actor</dt>
            <dd>{me.data?.actor ?? "unknown"}</dd>
            <dt>Authenticated via</dt>
            <dd>{me.data?.via ?? "unknown"}</dd>
            <dt>Session expires</dt>
            <dd>{me.data?.expires_at ? formatDate(new Date(me.data.expires_at * 1000).toISOString()) : "unknown"}</dd>
            <dt>Bind</dt>
            <dd className="mono">{caps.data?.bind.host}:{caps.data?.bind.port}</dd>
            <dt>Loopback only</dt>
            <dd>{caps.data?.bind.loopback_only ? "yes" : "no — remote bind allowed"}</dd>
          </dl>
        </Card>

        <Card title="Versions and capabilities">
          <dl className="kv">
            <dt>IRONCLAD</dt>
            <dd className="mono">{caps.data?.version ?? "unknown"}</dd>
            <dt>restic</dt>
            <dd className="mono">{caps.data?.restic.version ?? "unknown"}</dd>
            <dt>Exit code 10</dt>
            <dd>{caps.data?.restic.has_exit_code_10 ? "supported" : "emulated from stderr"}</dd>
            <dt>Native prune JSON</dt>
            <dd>{caps.data?.restic.has_prune_json ? "supported" : "text fallback"}</dd>
            <dt>SMTP</dt>
            <dd>{caps.data?.smtp_enabled ? "enabled (server config)" : "disabled"}</dd>
            <dt>License</dt>
            <dd>MIT</dd>
          </dl>
          {caps.data?.restic.advisories.map((advisory) => (
            <div key={advisory} className="mt1"><Banner tone="warn">{advisory}</Banner></div>
          ))}
        </Card>
      </div>

      <Card title="Doctor" subtitle={`Overall: ${doctor.data?.status ?? "unknown"}`}>
        <Table
          columns={[
            { key: "check", label: "Check" },
            { key: "status", label: "Status" },
            { key: "detail", label: "Detail" },
            { key: "hint", label: "Hint" },
          ]}
          rows={(doctor.data?.checks ?? []).map((check) => ({
            key: check.id,
            check: <span className="mono">{check.id}</span>,
            status: <Badge value={check.status} />,
            detail: <span className="small">{check.detail}</span>,
            hint: <span className="small muted">{check.hint}</span>,
          }))}
          empty="No checks."
        />
      </Card>

      <Card title="Effective configuration" subtitle="Read-only values from the server environment">
        <dl className="kv">
          {Object.entries(settings.data?.effective ?? {}).map(([key, value]) => (
            <div key={key} style={{ display: "contents" }}>
              <dt>{key.replaceAll("_", " ")}</dt>
              <dd className="mono small">{String(value)}</dd>
            </div>
          ))}
        </dl>
        <Banner tone="info">{settings.data?.secrets_note}</Banner>
      </Card>

      <Card title="Notifications" subtitle="In-app notifications for active findings">
        <Table
          columns={[
            { key: "severity", label: "Severity" },
            { key: "title", label: "Title" },
            { key: "status", label: "Delivery" },
            { key: "created", label: "Created" },
          ]}
          rows={(notifications.data ?? []).map((item) => ({
            key: item.id,
            severity: <Badge value={item.severity} />,
            title: item.title,
            status: <Badge value={item.delivery_status} />,
            created: formatDate(item.created_at),
          }))}
          empty="No notifications."
        />
      </Card>

      <Card title="Threat model summary">
        <ul className="small muted">
          <li>Local unprivileged users who can read repository files: restic encryption protects contents, but file metadata may leak.</li>
          <li>CSRF and XSS: session cookies are HttpOnly and SameSite=Strict, mutations need a CSRF header and same-origin request, and responses carry a strict CSP.</li>
          <li>Tampered repository metadata: detectable by check and restore drills, not prevented by encryption alone.</li>
          <li>Accidental overwrite: restores default to <code>--overwrite never</code>, destructive targets are blocked, and a typed confirmation is required for overwrite or delete.</li>
          <li>Bitrot and disk corruption: read-data checks and restore drills expose it.</li>
          <li>
            <strong>Ransomware or root compromise:</strong> a local repository writable by the host is
            not ransomware-proof. Keep an offline or append-only copy and test restoring it.
          </li>
        </ul>
        <p className="faint small">Full details: SECURITY.md in the repository.</p>
      </Card>
    </div>
  );
}
