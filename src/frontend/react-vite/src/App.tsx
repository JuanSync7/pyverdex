import { useEffect, useRef, useState } from "react";
import {
  api, Dimension, edgeLabel, failurePathLabel, fetchSession, FunctionCoverage,
  getApiBase, ProjectInfo, Report, sampleReportUrl, setApiBase, STATIC_DEMO,
  systemLabel,
} from "./api";
import { SkippedInputs } from "./SkippedInputs";
import { Terminal } from "./Terminal";

const STATUS_COLOR: Record<string, string> = {
  pass: "#1a7f37", fail: "#cf222e", warn: "#9a6700", not_run: "#6e7781", unknown: "#6e7781",
};

function Badge({ status }: { status: string }) {
  return (
    <span className="badge" style={{ background: STATUS_COLOR[status] ?? "#6e7781" }}>
      {status}
    </span>
  );
}

function DimensionCard({ d }: { d: Dimension }) {
  return (
    <div className="card dim">
      <div className="dim-head">
        <span className="dim-name">{d.name}</span>
        <Badge status={d.status} />
      </div>
      <div className="dim-head-line">{d.headline}</div>
    </div>
  );
}

// A report from an older engine can lack a field, so undefined reads as "no value" too.
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${String(v)}%`);

/** The message of whatever was thrown: an Error's `message`, else the value as text. */
function errText(e: unknown): string {
  if (typeof e === "object" && e !== null && "message" in e) {
    const message: unknown = e.message;
    if (typeof message === "string") return message;
  }
  return String(e);
}

/** One server-sent event of a run: a log line, or the final status with its report. */
interface RunEvent {
  log?: string;
  status?: string;
  report?: Report | null;
  error?: string | null;
}

function FunctionsTable({ funcs }: { funcs: FunctionCoverage[] }) {
  return (
    <table className="cov">
      <thead>
        <tr>
          <th>Module</th><th>Function</th><th>Tier</th>
          <th className="num">Line</th><th className="num">Missing</th>
          <th className="num">Branches</th><th className="num">Mutation</th>
        </tr>
      </thead>
      <tbody>
        {funcs.map((f, i) => (
          <tr key={i} className={f.is_boundary ? "boundary" : ""}>
            <td>{f.module}</td>
            <td>{f.function_name}</td>
            <td>{f.tier}</td>
            <td className="num" style={{ color: f.line_coverage_pct !== null && f.line_coverage_pct < 85 ? "#cf222e" : "#1a7f37" }}>
              {pct(f.line_coverage_pct)}
            </td>
            <td className="num">{f.missing_lines.length || "—"}</td>
            <td className="num">{f.branch_count ?? "—"}</td>
            <td className="num">
              {f.mutation_kill_rate === null ? "—" : `${String(Math.round(f.mutation_kill_rate * 100))}%`}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function App() {
  const [backend, setBackend] = useState(getApiBase());
  const live = !!backend || !STATIC_DEMO;

  const [path, setPath] = useState("");
  const [info, setInfo] = useState<ProjectInfo | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [logs, setLogs] = useState<string[]>([]);
  const [running, setRunning] = useState(false);
  const [apply, setApply] = useState(false);
  const [provider, setProvider] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (live) {
      // Pick up the per-process auth token (same-origin server) before any call.
      fetchSession()
        .then(() => api.default())
        .then((d) => { if (d.path) { setPath(d.path); return api.discover(d.path).then(setInfo); } })
        .catch((e: unknown) => { setErr(`backend unreachable: ${errText(e)}`); });
    } else {
      fetch(sampleReportUrl())
        .then((r) => r.json())
        .then(setReport)
        .catch(() => { setErr("could not load bundled sample report"); });
    }
  }, [live]);

  useEffect(() => {
    logRef.current?.scrollTo(0, logRef.current.scrollHeight);
  }, [logs]);

  const connect = () => { setApiBase(backend.trim()); location.reload(); };

  const discover = async () => {
    setErr(null);
    try { setInfo(await api.discover(path)); } catch (e) { setErr(errText(e)); }
  };

  const run = async () => {
    setErr(null); setLogs([]); setReport(null); setRunning(true);
    try {
      const { run_id, info } = await api.run(path, apply, provider);
      setInfo(info);
      const es = new EventSource(api.eventsUrl(run_id));
      es.onmessage = (e) => {
        const d = JSON.parse(e.data as string) as RunEvent;
        const line = d.log;
        if (line) setLogs((l) => [...l, line]);
        if (d.status) {
          if (d.report) setReport(d.report);
          if (d.error) setErr(d.error);
          setRunning(false); es.close();
        }
      };
      es.onerror = () => { setRunning(false); es.close(); };
    } catch (e) { setErr(errText(e)); setRunning(false); }
  };

  const termPath = info?.project_root || path;

  return (
    <div className="app">
      <header>
        <h1>pyverdex</h1>
        <span className="tagline">multi-dimensional test coverage · line · branch · edges · mutation · assertions</span>
        <span className={`mode ${live ? "modelive" : "modestatic"}`}>{live ? "LIVE" : "STATIC DEMO"}</span>
      </header>

      {!live && (
        <div className="notice">
          Static showcase (GitHub Pages) — rendering a bundled sample report.
          Interactive runs and the web terminal need the pyverdex backend. Run
          <code>pyverdex serve</code> (or <code>python3 scripts/serve_demo.py</code>) and paste its URL below to go live.
        </div>
      )}

      <section className="controls card">
        <input
          value={backend}
          onChange={(e) => { setBackend(e.target.value); }}
          placeholder="backend URL (blank = static demo), e.g. http://localhost:8000"
          spellCheck={false}
          style={{ flex: "1 1 280px" }}
        />
        <button onClick={connect}>{backend ? "Connect" : "Use static"}</button>
      </section>

      {live && (
        <section className="controls card">
          <input
            value={path}
            onChange={(e) => { setPath(e.target.value); }}
            placeholder="/path/to/any/pytest/project"
            spellCheck={false}
          />
          <button onClick={() => { void discover(); }} disabled={!path}>Discover</button>
          <select value={provider} onChange={(e) => { setProvider(e.target.value); }} title="LLM backend">
            <option value="">measure only (no LLM)</option>
            <option value="claude-code">claude-code (headless)</option>
            <option value="anthropic">anthropic API</option>
          </select>
          <label className="chk">
            <input type="checkbox" checked={apply} onChange={(e) => { setApply(e.target.checked); }} />
            apply-mode
          </label>
          <button className="primary" onClick={() => { void run(); }} disabled={!path || running}>
            {running ? "Running…" : "Run verification"}
          </button>
        </section>
      )}

      {err && <div className="error">{err}</div>}

      {info && live && (
        <section className="card info">
          <b>{info.project_root}</b> — source <code>{info.source_root}</code>,
          tests <code>{info.test_root}</code> · {info.source_count} source files ·{" "}
          {info.test_count} test files
          <details>
            <summary>files</summary>
            <div className="filelists">
              <div><h4>source</h4><ul>{info.source_files.map((f) => <li key={f}>{f}</li>)}</ul></div>
              <div><h4>tests</h4><ul>{info.test_files.map((f) => <li key={f}>{f}</li>)}</ul></div>
            </div>
          </details>
        </section>
      )}

      {report && (
        <>
          <SkippedInputs items={report.skipped_inputs ?? []} />
          <section className="verdict-row">
            <span className="verdict" style={{ background: STATUS_COLOR[report.overall_status] ?? "#6e7781" }}>
              {report.overall_status.toUpperCase()}
            </span>
            <span>
              line {pct(report.whole_line_coverage_pct)}
              {report.covered_lines !== null && ` (${String(report.covered_lines)}/${String(report.executable_lines)})`}
            </span>
            {report.whole_branch_coverage_pct !== null && (
              <span>branch {pct(report.whole_branch_coverage_pct)}</span>
            )}
            <span>{report.total_functions} functions</span>
            <span>
              {report.functions_with_line_gaps} line gaps ({report.boundary_gaps} boundary,
              avg {pct(report.overall_line_coverage_pct)})
            </span>
            <span>{edgeLabel(report)}</span>
            {systemLabel(report) && <span>{systemLabel(report)}</span>}
            {failurePathLabel(report) && <span>{failurePathLabel(report)}</span>}
            <span>mutation {report.mutation_kill_rate === null ? "—" : `${String(Math.round(report.mutation_kill_rate * 100))}%`}</span>
            <span>{report.weak_tests} weak tests</span>
          </section>

          <section className="dims">
            {report.dimensions.map((d) => <DimensionCard key={d.name} d={d} />)}
          </section>

          <section className="card">
            <h3>Functions</h3>
            <FunctionsTable funcs={report.functions} />
          </section>
        </>
      )}

      {live && (
        <section className="card logs">
          <h3>Run log</h3>
          <div className="logbox" ref={logRef}>
            {logs.length === 0 ? <span className="muted">no run yet</span> :
              logs.map((l, i) => <div key={i} className={l.startsWith("!") ? "logerr" : ""}>{l}</div>)}
          </div>
        </section>
      )}

      {live && termPath && (
        <section className="card term-card">
          <h3>Web terminal <span className="muted">({termPath})</span></h3>
          <Terminal key={termPath} path={termPath} wsBase={backend} />
        </section>
      )}

      <footer>pyverdex · LangGraph engine · vendored juansync tools</footer>
    </div>
  );
}
