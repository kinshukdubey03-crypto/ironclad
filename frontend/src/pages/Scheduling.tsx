import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useSchedules, queryKeys } from "../api/hooks";
import type { Schedule } from "../api/types";
import {
  Badge,
  Banner,
  Button,
  Card,
  ErrorPanel,
  Loading,
  Modal,
  Table,
  formatDate,
} from "../components/ui";

interface Units {
  service: string;
  timer: string;
  service_content: string;
  timer_content: string;
}

export default function Scheduling() {
  const schedules = useSchedules();
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<"user" | "system">("user");
  const [previewFor, setPreviewFor] = useState<Schedule | null>(null);

  const units = useQuery({
    queryKey: ["units", previewFor?.job_id, mode],
    queryFn: () => api<Units>(`/schedules/${previewFor?.job_id}/preview-units?mode=${mode}`),
    enabled: Boolean(previewFor),
  });

  const action = useMutation({
    mutationFn: ({ jobId, op }: { jobId: string; op: "install" | "sync" }) =>
      api<Schedule>(`/schedules/${jobId}/${op}`, { method: "POST", body: { mode } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.schedules }),
  });

  const remove = useMutation({
    mutationFn: (jobId: string) =>
      api<Schedule>(`/schedules/${jobId}?mode=${mode}`, { method: "DELETE" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.schedules }),
  });

  if (schedules.isLoading) return <Loading label="Loading schedules" />;
  if (schedules.error) return <ErrorPanel error={schedules.error} />;

  const manualOnly = (schedules.data ?? []).some((row) => row.sync_status === "UNSUPPORTED");

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Scheduling</h1>
          <p>
            IRONCLAD generates hardened systemd units and reads live state back. It never touches
            units that are not marked <code># Managed-By: IRONCLAD</code>.
          </p>
        </div>
        <div className="row">
          <label className="small muted" htmlFor="sched-mode">Mode</label>
          <select id="sched-mode" value={mode} onChange={(event) => setMode(event.target.value as "user" | "system")} style={{ width: 120 }}>
            <option value="user">user</option>
            <option value="system">system</option>
          </select>
        </div>
      </div>

      {manualOnly && (
        <Banner tone="warn">
          At least one schedule is <strong>MANUAL_ONLY</strong>. systemd is not available, so no
          automatic runs will happen. Use <code>ironclad jobs run &lt;id&gt;</code> or another
          scheduler.
        </Banner>
      )}
      {mode === "system" && (
        <Banner tone="warn">
          System mode writes to <code>/etc/systemd/system</code> and normally needs root. IRONCLAD
          does not run sudo for you.
        </Banner>
      )}
      {mode === "user" && (
        <Banner tone="info">
          User timers stop when the user logs out unless lingering is enabled:
          <code> loginctl enable-linger $USER</code>.
        </Banner>
      )}

      <Card title="Schedules">
        <Table
          columns={[
            { key: "job", label: "Job" },
            { key: "kind", label: "Kind" },
            { key: "backend", label: "Backend" },
            { key: "sync", label: "Sync" },
            { key: "next", label: "Next run" },
            { key: "missed", label: "Missed" },
            { key: "actions", label: "Actions" },
          ]}
          rows={(schedules.data ?? []).map((row) => ({
            key: row.job_id,
            job: row.job_name,
            kind: <span className="small">{row.schedule_kind}{row.schedule_expr ? ` (${row.schedule_expr})` : ""}</span>,
            backend: row.backend,
            sync: <Badge value={row.sync_status} />,
            next: formatDate(row.next_run_at),
            missed: row.missed_run ? <span className="badge crit">missed</span> : "no",
            actions: (
              <span className="row">
                <Button size="small" onClick={() => setPreviewFor(row)}>Units</Button>
                <Button size="small" onClick={() => action.mutate({ jobId: row.job_id, op: "sync" })}>Sync</Button>
                <Button size="small" variant="primary" onClick={() => action.mutate({ jobId: row.job_id, op: "install" })}>
                  Install
                </Button>
                <Button size="small" variant="danger" onClick={() => remove.mutate(row.job_id)}>Remove</Button>
              </span>
            ),
          }))}
          empty="No jobs with schedules."
        />
        {(action.isError || remove.isError) && (
          <div className="mt1"><ErrorPanel error={action.error ?? remove.error} /></div>
        )}
      </Card>

      <Modal title={`Units for ${previewFor?.job_name ?? ""}`} open={Boolean(previewFor)} onClose={() => setPreviewFor(null)}>
        <p className="small muted">
          Persistent=true, RandomizedDelaySec=5m, AccuracySec=1m, NoNewPrivileges=true,
          PrivateTmp=true, UMask=0077.
        </p>
        {units.isLoading && <Loading label="Rendering units" />}
        {units.error && <ErrorPanel error={units.error} />}
        {units.data && (
          <div className="stack">
            <h3>{units.data.service}</h3>
            <pre className="log">{units.data.service_content}</pre>
            <h3>{units.data.timer}</h3>
            <pre className="log">{units.data.timer_content}</pre>
          </div>
        )}
      </Modal>
    </div>
  );
}
