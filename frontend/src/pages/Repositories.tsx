import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useCapabilities, useRepositories, queryKeys } from "../api/hooks";
import type { Repository } from "../api/types";
import {
  Badge,
  Banner,
  Button,
  Card,
  ErrorPanel,
  Field,
  Loading,
  Modal,
  Table,
  formatBytes,
  formatDate,
} from "../components/ui";

interface LockInfo {
  id: string;
  time: string;
  hostname: string;
  username: string;
  pid: number | null;
}

export default function Repositories() {
  const repos = useRepositories();
  const caps = useCapabilities();
  const queryClient = useQueryClient();
  const [showAdd, setShowAdd] = useState(false);
  const [locksFor, setLocksFor] = useState<Repository | null>(null);
  const [removeFor, setRemoveFor] = useState<Repository | null>(null);
  const [form, setForm] = useState({
    name: "",
    location: "",
    credential_type: "password_file",
    credential_ref: "",
    sentinel_required: false,
  });

  const locks = useQuery({
    queryKey: ["locks", locksFor?.id],
    queryFn: () => api<LockInfo[]>(`/repositories/${locksFor?.id}/locks`),
    enabled: Boolean(locksFor),
  });

  const create = useMutation({
    mutationFn: () => api<Repository>("/repositories", { method: "POST", body: form }),
    onSuccess: () => {
      setShowAdd(false);
      setForm({ name: "", location: "", credential_type: "password_file", credential_ref: "", sentinel_required: false });
      queryClient.invalidateQueries({ queryKey: queryKeys.repos });
      queryClient.invalidateQueries({ queryKey: queryKeys.overview });
    },
  });

  const action = useMutation({
    mutationFn: ({ id, op }: { id: string; op: "init" | "probe" }) =>
      api<Repository>(`/repositories/${id}/${op}`, { method: "POST" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.repos });
      queryClient.invalidateQueries({ queryKey: queryKeys.overview });
    },
  });

  const unlock = useMutation({
    mutationFn: (repo: Repository) =>
      api<{ unlocked: boolean }>(`/repositories/${repo.id}/unlock`, {
        method: "POST",
        body: { confirm: true, remove_all: false },
      }),
    onSuccess: () => {
      setLocksFor(null);
      queryClient.invalidateQueries({ queryKey: ["locks"] });
    },
  });

  const remove = useMutation({
    mutationFn: (repo: Repository) =>
      api<{ deleted: boolean }>(`/repositories/${repo.id}`, {
        method: "DELETE",
        body: { confirm: true },
      }),
    onSuccess: () => {
      setRemoveFor(null);
      queryClient.invalidateQueries({ queryKey: queryKeys.repos });
    },
  });

  if (repos.isLoading) return <Loading label="Loading repositories" />;
  if (repos.error) return <ErrorPanel error={repos.error} />;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Repositories</h1>
          <p>
            IRONCLAD stores only a credential reference. The password itself stays in a mode-0600
            file or an environment variable on the server.
          </p>
        </div>
        <Button variant="primary" onClick={() => setShowAdd(true)}>
          Add repository
        </Button>
      </div>

      {caps.data?.restic.advisories.map((advisory) => (
        <Banner key={advisory} tone="warn">
          <strong>restic advisory:</strong> {advisory}
        </Banner>
      ))}

      <Card title="Local repositories" subtitle="restic 0.20.0 or newer recommended">
        <Table
          columns={[
            { key: "name", label: "Name" },
            { key: "state", label: "State" },
            { key: "location", label: "Location" },
            { key: "snapshots", label: "Snapshots", numeric: true },
            { key: "size", label: "Repository size", numeric: true },
            { key: "probed", label: "Last probe" },
            { key: "actions", label: "Actions" },
          ]}
          rows={(repos.data ?? []).map((repo) => ({
            id: repo.id,
            name: repo.name,
            state: (
              <span className="row">
                <Badge value={repo.availability_state} />
                {!repo.is_initialized && <span className="badge muted">not initialised</span>}
              </span>
            ),
            location: <span className="mono small truncate" title={repo.location}>{repo.location}</span>,
            snapshots: repo.snapshot_count ?? "—",
            size: formatBytes(repo.total_bytes),
            probed: formatDate(repo.last_probe_at),
            actions: (
              <span className="row">
                <Button size="small" onClick={() => action.mutate({ id: repo.id, op: "probe" })}>
                  Probe
                </Button>
                <Button size="small" onClick={() => action.mutate({ id: repo.id, op: "init" })}>
                  Init
                </Button>
                <Button size="small" onClick={() => setLocksFor(repo)}>
                  Locks
                </Button>
                <Button size="small" variant="danger" onClick={() => setRemoveFor(repo)}>
                  Remove
                </Button>
              </span>
            ),
          }))}
          empty="No repositories yet."
        />
        {action.isError && <div className="mt1"><ErrorPanel error={action.error} /></div>}
      </Card>

      <Card title="Backend support" subtitle="Only the local backend is selectable in v1.0.0">
        <Table
          columns={[
            { key: "type", label: "Backend" },
            { key: "status", label: "Status" },
            { key: "detail", label: "Detail" },
          ]}
          rows={(caps.data?.backends ?? []).map((backend) => ({
            id: backend.type,
            type: backend.label,
            status: <Badge value={backend.status === "IMPLEMENTED" ? "AVAILABLE" : "UNSUPPORTED"} label={backend.status.toLowerCase()} />,
            detail: <span className="muted small">{backend.detail || "Fully supported."}</span>,
          }))}
          empty="Capabilities unavailable."
        />
      </Card>

      <Modal
        title="Add local repository"
        open={showAdd}
        onClose={() => setShowAdd(false)}
        footer={
          <>
            <Button variant="primary" onClick={() => create.mutate()} disabled={create.isPending || !form.name || !form.location}>
              {create.isPending ? "Initialising…" : "Add and initialise"}
            </Button>
            <Button variant="ghost" onClick={() => setShowAdd(false)}>
              Cancel
            </Button>
          </>
        }
      >
        <Field label="Name" htmlFor="repo-name">
          <input id="repo-name" type="text" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
        </Field>
        <Field label="Location" htmlFor="repo-location" hint="Absolute path. restic initialises the directory.">
          <input id="repo-location" type="text" value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} placeholder="/srv/backups/ironclad" required />
        </Field>
        <Field label="Credential type" htmlFor="repo-cred-type" hint="password_command credentials are not supported in v1.0.0.">
          <select id="repo-cred-type" value={form.credential_type} onChange={(e) => setForm({ ...form, credential_type: e.target.value })}>
            <option value="password_file">password_file</option>
            <option value="env_var">env_var</option>
          </select>
        </Field>
        <Field
          label={form.credential_type === "password_file" ? "Password file path" : "Environment variable name"}
          htmlFor="repo-cred-ref"
          hint={
            form.credential_type === "password_file"
              ? "Must be a regular file with mode 0600, owned by the service user."
              : "The variable must be set in the IRONCLAD service environment."
          }
        >
          <input id="repo-cred-ref" type="text" value={form.credential_ref} onChange={(e) => setForm({ ...form, credential_ref: e.target.value })} required />
        </Field>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={form.sentinel_required}
            onChange={(e) => setForm({ ...form, sentinel_required: e.target.checked })}
          />
          Require a .ironclad-repo-sentinel marker (use for removable mounts)
        </label>
        {create.isError && <div className="mt1"><ErrorPanel error={create.error} /></div>}
      </Modal>

      <Modal title={`Locks for ${locksFor?.name ?? ""}`} open={Boolean(locksFor)} onClose={() => setLocksFor(null)}>
        <p className="muted small">
          restic locks stop concurrent writes. A stale lock is not proof that no run is active.
          Confirm before you unlock.
        </p>
        {locks.isLoading && <Loading label="Reading locks" />}
        {locks.error && <ErrorPanel error={locks.error} />}
        {locks.data && (
          <Table
            columns={[
              { key: "id", label: "Lock id" },
              { key: "time", label: "Created" },
              { key: "host", label: "Host" },
              { key: "pid", label: "PID" },
            ]}
            rows={locks.data.map((lock) => ({
              key: lock.id,
              id: <span className="mono small">{lock.id}</span>,
              time: formatDate(lock.time),
              host: `${lock.hostname} ${lock.username}`,
              pid: lock.pid ?? "—",
            }))}
            empty="No restic locks."
          />
        )}
        {unlock.isError && <div className="mt1"><ErrorPanel error={unlock.error} /></div>}
        <div className="row mt1">
          <Button
            variant="danger"
            disabled={unlock.isPending || !locks.data?.length}
            onClick={() => locksFor && unlock.mutate(locksFor)}
          >
            {unlock.isPending ? "Unlocking…" : "Unlock repository"}
          </Button>
          <span className="faint small">IRONCLAD never unlocks automatically.</span>
        </div>
      </Modal>

      <Modal title={`Remove ${removeFor?.name ?? ""}?`} open={Boolean(removeFor)} onClose={() => setRemoveFor(null)}>
        <Banner tone="warn">
          This removes only the IRONCLAD record. Repository data and snapshots on disk are not
          deleted. Jobs must be removed first.
        </Banner>
        {remove.isError && <div className="mt1"><ErrorPanel error={remove.error} /></div>}
        <div className="row mt1">
          <Button variant="danger" onClick={() => removeFor && remove.mutate(removeFor)} disabled={remove.isPending}>
            Remove record
          </Button>
          <Button variant="ghost" onClick={() => setRemoveFor(null)}>
            Cancel
          </Button>
        </div>
      </Modal>
    </div>
  );
}
