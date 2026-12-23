import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useIntelligence } from "../api/hooks";
import type { RpoMetric } from "../api/types";
import {
  Badge,
  Banner,
  Card,
  ErrorPanel,
  Loading,
  Table,
  formatDuration,
} from "../components/ui";

function seconds(value: number | null): string {
  return value === null ? "unknown" : formatDuration(value);
}

function RtoDetail({ metric }: { metric: RpoMetric }) {
  const throughput = metric.throughput_mb_s as
    | { min: number | null; median: number | null; p95: number | null }
    | undefined;
  return (
    <div className="small muted">
      <div>Data source: {metric.data_source}</div>
      <div>Samples: {metric.sample_count}</div>
      {typeof metric.median_seconds === "number" && (
        <div>
          min {seconds(metric.min_seconds as number)} · median {seconds(metric.median_seconds)} · p95{" "}
          {seconds(metric.p95_seconds as number)}
        </div>
      )}
      {throughput?.median != null && <div>median throughput {throughput.median} MiB/s</div>}
      <div>{metric.methodology_note}</div>
    </div>
  );
}

export default function Intelligence() {
  const { data, error, isLoading } = useIntelligence();

  if (isLoading) return <Loading label="Calculating RPO and RTO" />;
  if (error) return <ErrorPanel error={error} />;
  if (!data) return <div className="empty">No intelligence data.</div>;

  const rpoPoints = data.jobs
    .filter((job) => typeof job.rpo.value === "number")
    .map((job) => ({
      name: job.job_name,
      hours: Number(((job.rpo.value as number) / 3600).toFixed(2)),
    }));

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Recovery intelligence</h1>
          <p>
            RPO is measured from the last full successful backup. RTO uses measured restores and
            drills only. When there are no samples, the answer is INSUFFICIENT_DATA, never a
            guessed throughput constant.
          </p>
        </div>
      </div>

      <div className="grid cols-2">
        <Card title="System RPO" subtitle="Worst case across enabled jobs">
          <div className="row mb1">
            <Badge value={data.system_rpo.status} />
            <span className="stat-value">{seconds(data.system_rpo.value)}</span>
          </div>
          <RtoDetail metric={data.system_rpo} />
        </Card>
        <Card title="System RTO" subtitle="Measured restore performance">
          <div className="row mb1">
            <Badge value={data.system_rto.status} />
            <span className="stat-value">
              {typeof data.system_rto.value === "number" ? seconds(data.system_rto.value) : "—"}
            </span>
          </div>
          <RtoDetail metric={data.system_rto} />
        </Card>
      </div>

      {data.system_rto.status === "INSUFFICIENT_DATA" && (
        <Banner tone="warn">
          No completed restore or restore drill has been measured yet. Run a drill from the
          Verification page to produce real RTO data.
        </Banner>
      )}

      <Card title="RPO exposure" subtitle="Time since the last full successful backup, per job">
        {rpoPoints.length === 0 ? (
          <div className="empty">No job has a full successful backup yet, so no RPO can be plotted.</div>
        ) : (
          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer>
              <BarChart data={rpoPoints} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
                <CartesianGrid stroke="#25303d" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" stroke="#9aa8ba" tick={{ fontSize: 12 }} />
                <YAxis stroke="#9aa8ba" tick={{ fontSize: 12 }} unit="h" />
                <Tooltip
                  contentStyle={{ background: "#11161d", border: "1px solid #25303d", color: "#dbe4ef" }}
                  formatter={(value: number) => [`${value} hours`, "RPO"]}
                />
                <Bar dataKey="hours" fill="#3d8fe0" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>

      <Card title="Per-job metrics">
        <Table
          columns={[
            { key: "job", label: "Job" },
            { key: "rpo", label: "RPO", numeric: true },
            { key: "rpo_state", label: "RPO state" },
            { key: "target", label: "Target", numeric: true },
            { key: "rto", label: "RTO", numeric: true },
            { key: "rto_state", label: "RTO state" },
          ]}
          rows={data.jobs.map((job) => ({
            key: job.job_id,
            job: job.job_name,
            rpo: seconds(job.rpo.value),
            rpo_state: <Badge value={job.rpo.status} />,
            target: job.rpo.target === null ? "not set" : formatDuration(job.rpo.target),
            rto: typeof job.rto.value === "number" ? seconds(job.rto.value) : "—",
            rto_state: <Badge value={job.rto.status} />,
          }))}
          empty="No jobs."
        />
      </Card>
    </div>
  );
}
