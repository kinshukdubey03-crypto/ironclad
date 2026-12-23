import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useRepositories, useRestores, useSnapshots, queryKeys } from "../api/hooks";
import type { RestoreOperation, RestorePreview } from "../api/types";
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

const STEPS = [
  "Repository",
  "Snapshot",
  "Destination",
  "Policy",
  "Preview",
  "Confirm",
  "Execute",
  "Report",
];

export default function RestoreCenter() {
  const repos = useRepositories();
  const history = useRestores();
  const queryClient = useQueryClient();
  const [repoId, setRepoId] = useState<string>("");
  const [snapshotId, setSnapshotId] = useState<string>("");
  const [target, setTarget] = useState("");
  const [overwrite, setOverwrite] = useState("never");
  const [include, setInclude] = useState("");
  const [exclude, setExclude] = useState("");
  const [subpath, setSubpath] = useState("");
  const [deleteExtraneous, setDeleteExtraneous] = useState(false);
  const [verify, setVerify] = useState(true);
  const [sparse, setSparse] = useState(true);
  const [preview, setPreview] = useState<RestorePreview | null>(null);
  const [typedTarget, setTypedTarget] = useState("");
  const [result, setResult] = useState<RestoreOperation | null>(null);
  const [reportText, setReportText] = useState<string | null>(null);

  const activeRepo = repoId || repos.data?.[0]?.id || "";
  const snapshots = useSnapshots(activeRepo || null);

  const previewMutation = useMutation({
    mutationFn: () =>
      api<RestorePreview>("/restores/preview", {
        method: "POST",
        body: {
          repository_id: activeRepo,
          snapshot_id: snapshotId,
          target_path: target,
          overwrite,
          subpath: subpath || null,
          include_patterns: include.split("\n").map((p) => p.trim()).filter(Boolean),
          exclude_patterns: exclude.split("\n").map((p) => p.trim()).filter(Boolean),
          delete: deleteExtraneous,
          verify,
          sparse,
        },
      }),
    onSuccess: (data) => {
      setPreview(data);
      setResult(null);
      setReportText(null);
    },
  });

  const executeMutation = useMutation({
    mutationFn: () =>
      api<RestoreOperation>("/restores/execute", {
        method: "POST",
        body: {
          operation_id: preview?.operation_id,
          preview_token: preview?.preview_token,
          typed_target_path: typedTarget || null,
        },
      }),
    onSuccess: (data) => {
      setResult(data);
      queryClient.invalidateQueries({ queryKey: queryKeys.restores });
      queryClient.invalidateQueries({ queryKey: queryKeys.overview });
    },
  });

  const reportMutation = useMutation({
    mutationFn: () =>
      api<{ report: unknown; content: string; path: string }>(
        `/restores/${result?.id}/report?format=html`,
      ),
    onSuccess: (data) => setReportText(data.content),
  });

  const step = result ? 7 : preview ? 5 : target && snapshotId ? 4 : snapshotId ? 3 : activeRepo ? 1 : 0;
  const needsTyped = preview?.needs_typed_confirmation ?? (overwrite !== "never" || deleteExtraneous);

  if (repos.isLoading) return <Loading label="Loading restore center" />;
  if (repos.error) return <ErrorPanel error={repos.error} />;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Restore Center</h1>
          <p>
            Preview first. The preview issues a single-use, short-lived token. Overwrite and delete
            operations also need the exact target path typed back. The default is
            <code> --overwrite never</code>.
          </p>
        </div>
      </div>

      <div className="steps" aria-label="Restore workflow steps">
        {STEPS.map((label, index) => (
          <span key={label} className={index === step ? "active" : index < step ? "done" : ""}>
            {index + 1}. {label}
          </span>
        ))}
      </div>

      <div className="grid cols-2">
        <Card title="1–3. Source and destination">
          <Field label="Repository" htmlFor="r-repo">
            <select
              id="r-repo"
              value={activeRepo}
              onChange={(event) => {
                setRepoId(event.target.value);
                setSnapshotId("");
                setPreview(null);
              }}
            >
              {(repos.data ?? []).map((repo) => (
                <option key={repo.id} value={repo.id}>
                  {repo.name} ({repo.availability_state})
                </option>
              ))}
            </select>
          </Field>
          <Field label="Snapshot" htmlFor="r-snap" hint="Verified snapshots are marked in the list.">
            <select id="r-snap" value={snapshotId} onChange={(event) => { setSnapshotId(event.target.value); setPreview(null); }}>
              <option value="">Select a snapshot</option>
              {(snapshots.data ?? []).map((snapshot) => (
                <option key={snapshot.id} value={snapshot.id}>
                  {snapshot.short_id} · {formatDate(snapshot.time)} · {snapshot.assurance}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Snapshot subfolder" htmlFor="r-subpath" hint="Optional. Restored as snapshot:subfolder.">
            <input id="r-subpath" type="text" value={subpath} onChange={(event) => setSubpath(event.target.value)} placeholder="home/me/documents" />
          </Field>
          <Field label="Restore target" htmlFor="r-target" hint="Absolute path. Protected system paths and the repository itself are blocked.">
            <input id="r-target" type="text" value={target} onChange={(event) => { setTarget(event.target.value); setPreview(null); }} placeholder="/srv/restore-test" required />
          </Field>
        </Card>

        <Card title="4–5. Conflict policy and preview">
          <div className="grid cols-2">
            <Field label="Overwrite mode" htmlFor="r-overwrite">
              <select id="r-overwrite" value={overwrite} onChange={(event) => setOverwrite(event.target.value)}>
                <option value="never">never (default)</option>
                <option value="if-changed">if-changed</option>
                <option value="if-newer">if-newer</option>
                <option value="always">always</option>
              </select>
            </Field>
            <div className="field">
              <span className="small muted">Options</span>
              <label className="checkbox">
                <input type="checkbox" checked={verify} onChange={(e) => setVerify(e.target.checked)} />
                Verify during restore
              </label>
              <label className="checkbox">
                <input type="checkbox" checked={sparse} onChange={(e) => setSparse(e.target.checked)} />
                Sparse files
              </label>
              <label className="checkbox">
                <input type="checkbox" checked={deleteExtraneous} onChange={(e) => setDeleteExtraneous(e.target.checked)} />
                Delete extraneous files
              </label>
            </div>
          </div>
          <div className="grid cols-2">
            <Field label="Include patterns" htmlFor="r-include" hint="One pattern per line. Needed for scoped deletes.">
              <textarea id="r-include" value={include} onChange={(event) => { setInclude(event.target.value); setPreview(null); }} />
            </Field>
            <Field label="Exclude patterns" htmlFor="r-exclude">
              <textarea id="r-exclude" value={exclude} onChange={(event) => { setExclude(event.target.value); setPreview(null); }} />
            </Field>
          </div>
          {deleteExtraneous && !include.trim() && !exclude.trim() && (
            <Banner tone="warn">
              Delete needs at least one include or exclude pattern. IRONCLAD refuses an unscoped
              delete.
            </Banner>
          )}
          <Button
            variant="primary"
            disabled={previewMutation.isPending || !snapshotId || !target}
            onClick={() => previewMutation.mutate()}
          >
            {previewMutation.isPending ? "Computing preview…" : "Generate preview"}
          </Button>
          {previewMutation.isError && <div className="mt1"><ErrorPanel error={previewMutation.error} /></div>}
        </Card>
      </div>

      {preview && (
        <Card title="Preview" subtitle={`Token expires at ${formatDate(preview.expires_at)}`}>
          <div className="grid cols-3 mb1">
            <div><div className="stat-label">Matched files</div><div className="stat-value">{preview.entries_matched}</div></div>
            <div><div className="stat-label">Conflicts</div><div className="stat-value">{preview.conflict_count}</div></div>
            <div><div className="stat-label">Bytes required</div><div className="stat-value">{formatBytes(preview.bytes_required)}</div></div>
          </div>
          {preview.warnings.length > 0 && (
            <div className="stack mb1">
              {preview.warnings.map((warning) => (
                <Banner key={warning} tone="warn">{warning}</Banner>
              ))}
            </div>
          )}
          {preview.conflict_sample.length > 0 && (
            <Table
              columns={[
                { key: "path", label: "Conflicting path" },
                { key: "type", label: "Type" },
                { key: "size", label: "Size", numeric: true },
              ]}
              rows={preview.conflict_sample.map((conflict) => ({
                key: conflict.path,
                path: <span className="mono small truncate">{conflict.path}</span>,
                type: conflict.type,
                size: formatBytes(conflict.size),
              }))}
            />
          )}
          <div className="mt1 stack">
            {needsTyped && (
              <Field
                label="Typed confirmation"
                htmlFor="r-typed"
                hint={`Type the exact target path to confirm: ${preview.target_path}`}
              >
                <input id="r-typed" type="text" value={typedTarget} onChange={(event) => setTypedTarget(event.target.value)} />
              </Field>
            )}
            <div className="row">
              <Button
                variant="primary"
                disabled={executeMutation.isPending || (needsTyped && typedTarget !== preview.target_path)}
                onClick={() => executeMutation.mutate()}
              >
                {executeMutation.isPending ? "Restoring…" : "Execute restore"}
              </Button>
              <Button variant="ghost" onClick={() => setPreview(null)}>
                Discard preview
              </Button>
            </div>
            {executeMutation.isError && <ErrorPanel error={executeMutation.error} />}
          </div>
        </Card>
      )}

      {result && (
        <Card title="Recovery result" subtitle={`Operation ${result.id}`}>
          <div className="row mb1">
            <Badge value={result.status} />
            {result.verification_passed !== null && (
              <Badge value={result.verification_passed ? "PASSED" : "FAILED"} label={result.verification_passed ? "verified" : "not verified"} />
            )}
            <span className="muted small">
              {result.files_restored ?? 0} files · {formatBytes(result.bytes_restored)} · {result.duration_seconds ?? 0}s
            </span>
          </div>
          {result.error_message && <Banner tone="crit">{result.error_message}</Banner>}
          <div className="row mt1">
            <Button onClick={() => reportMutation.mutate()} disabled={reportMutation.isPending}>
              {reportMutation.isPending ? "Building…" : "Load HTML report"}
            </Button>
            {reportMutation.isError && <ErrorPanel error={reportMutation.error} />}
          </div>
          {reportText && (
            <div className="mt1">
              <p className="small muted">
                HTML report generated with escaped content. Open it from the data directory for a
                printable copy.
              </p>
              <pre className="log">{reportText.slice(0, 4000)}</pre>
            </div>
          )}
          {executeMutation.isError && <ErrorPanel error={executeMutation.error} />}
        </Card>
      )}

      <Card title="Restore history" subtitle="Every attempt is recorded, including failures">
        {history.isLoading && <Loading label="Loading history" />}
        {history.error && <ErrorPanel error={history.error} />}
        <Table
          columns={[
            { key: "id", label: "Operation" },
            { key: "status", label: "Status" },
            { key: "target", label: "Target" },
            { key: "files", label: "Files", numeric: true },
            { key: "verified", label: "Verified" },
            { key: "started", label: "Started" },
          ]}
          rows={(history.data ?? []).map((operation) => ({
            key: operation.id,
            id: <span className="mono small" title={operation.id}>{operation.id.slice(0, 8)}</span>,
            status: <Badge value={operation.status} />,
            target: <span className="mono small truncate">{operation.target_path}</span>,
            files: operation.files_restored ?? "—",
            verified: operation.verification_passed === null ? "—" : operation.verification_passed ? "yes" : "no",
            started: formatDate(operation.started_at),
          }))}
          empty="No restores recorded."
        />
      </Card>

    </div>
  );
}
