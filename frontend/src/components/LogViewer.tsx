import { useEffect, useRef, useState } from "react";

interface LogLine {
  ts?: string;
  event?: string;
  message?: string;
  [key: string]: unknown;
}

export default function LogViewer({ runId, onFinished }: { runId: string; onFinished?: () => void }) {
  const [lines, setLines] = useState<LogLine[]>([]);
  const [connection, setConnection] = useState<"connecting" | "live" | "closed">("connecting");
  const boxRef = useRef<HTMLDivElement>(null);
  const finished = useRef(false);

  useEffect(() => {
    setLines([]);
    setConnection("connecting");
    finished.current = false;
    const source = new EventSource(`/api/v1/runs/${runId}/stream`);
    source.onopen = () => setConnection("live");
    source.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data) as LogLine;
        setLines((current) => [...current.slice(-499), parsed]);
        if (parsed.event === "terminal") {
          setConnection("closed");
          source.close();
          if (!finished.current) {
            finished.current = true;
            onFinished?.();
          }
        }
      } catch {
        setLines((current) => [...current.slice(-499), { message: event.data }]);
      }
    };
    source.onerror = () => {
      setConnection("closed");
      source.close();
    };
    return () => source.close();
  }, [runId, onFinished]);

  useEffect(() => {
    boxRef.current?.scrollTo({ top: boxRef.current.scrollHeight });
  }, [lines]);

  function describe(line: LogLine): string {
    if (line.event === "progress" && typeof line.restic === "object" && line.restic) {
      const restic = line.restic as Record<string, unknown>;
      const action = String(restic.action ?? restic.message_type ?? "progress");
      const files = restic.total_files != null ? `${restic.total_files} files` : "";
      const bytes = restic.bytes_done != null ? `${restic.bytes_done} bytes` : "";
      const percent = restic.percent_done != null ? `${Number(restic.percent_done).toFixed(1)}%` : "";
      return [action, percent, files, bytes].filter(Boolean).join(" · ");
    }
    if (line.message) return String(line.message);
    return JSON.stringify(line);
  }

  return (
    <div>
      <div className="row mb1 small muted">
        <span>Connection: {connection}</span>
        <span className="spacer" />
        <span>{lines.length} events</span>
      </div>
      <div className="log" ref={boxRef} role="log" aria-live="polite" aria-label="Backup run log">
        {lines.length === 0 && <div className="faint">Waiting for run events…</div>}
        {lines.map((line, index) => (
          <div key={`${line.ts ?? ""}-${index}`}>
            <span className="faint">{line.ts ?? ""}</span> <span>[{line.event ?? "event"}]</span>{" "}
            {describe(line)}
          </div>
        ))}
      </div>
    </div>
  );
}
