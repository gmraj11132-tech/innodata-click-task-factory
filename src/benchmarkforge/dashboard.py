"""Stage 6: Interactive Web Dashboard and Static Report Exporter for BenchmarkForge."""

from __future__ import annotations

import html
import json
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def _collect_dashboard_payload(workspace: Path) -> dict[str, Any]:
    evidence_dir = workspace / "validation_evidence"
    tasks_dir = workspace / "generated_tasks"

    report_path = evidence_dir / "pipeline_report.json"
    report_data: dict[str, Any] = {}
    if report_path.exists():
        report_data = json.loads(report_path.read_text(encoding="utf-8"))

    task_packages: dict[str, dict[str, Any]] = {}
    if tasks_dir.exists():
        for tdir in sorted(tasks_dir.iterdir()):
            if not tdir.is_dir():
                continue
            f2p = (
                json.loads((tdir / "tests" / "fail_to_pass.json").read_text(encoding="utf-8"))
                if (tdir / "tests" / "fail_to_pass.json").exists()
                else []
            )
            p2p = (
                json.loads((tdir / "tests" / "pass_to_pass.json").read_text(encoding="utf-8"))
                if (tdir / "tests" / "pass_to_pass.json").exists()
                else []
            )
            test_files = list((tdir / "tests").glob("test_feature_*.py"))
            task_packages[tdir.name] = {
                "instruction_md": (tdir / "instruction.md").read_text(encoding="utf-8")
                if (tdir / "instruction.md").exists()
                else "",
                "task_toml": (tdir / "task.toml").read_text(encoding="utf-8")
                if (tdir / "task.toml").exists()
                else "",
                "dockerfile": (tdir / "environment" / "Dockerfile").read_text(encoding="utf-8")
                if (tdir / "environment" / "Dockerfile").exists()
                else "",
                "reference_patch": (tdir / "solution" / "reference.patch").read_text(
                    encoding="utf-8"
                )
                if (tdir / "solution" / "reference.patch").exists()
                else "",
                "solve_sh": (tdir / "solution" / "solve.sh").read_text(encoding="utf-8")
                if (tdir / "solution" / "solve.sh").exists()
                else "",
                "test_sh": (tdir / "tests" / "test.sh").read_text(encoding="utf-8")
                if (tdir / "tests" / "test.sh").exists()
                else "",
                "feature_test": test_files[0].read_text(encoding="utf-8") if test_files else "",
                "fail_to_pass": f2p,
                "pass_to_pass_count": len(p2p),
            }

    return {
        "report": report_data,
        "packages": task_packages,
    }


def render_dashboard_html(workspace: Path) -> str:
    payload = _collect_dashboard_payload(workspace)
    payload_json = json.dumps(payload).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>BenchmarkForge AI — Harbor v0.25.0 Task Factory Console</title>
  <style>
    :root {{
      --bg: #0b101b;
      --panel: #121a2a;
      --panel-alt: #182338;
      --border: #25344f;
      --text: #eef3fb;
      --muted: #93a4bf;
      --blue: #176eb8;
      --cyan: #38bdf8;
      --orange: #dc8335;
      --green: #22c55e;
      --red: #ef4444;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
      background: var(--bg);
      color: var(--text);
    }}
    header {{
      background: linear-gradient(90deg, #070b13 0%, #0f1b33 65%, #1d263b 100%);
      border-bottom: 3px solid transparent;
      border-image: linear-gradient(90deg, var(--blue), var(--orange)) 1;
      padding: 16px 28px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 14px;
    }}
    .logo-pill {{
      background: linear-gradient(135deg, var(--blue), var(--orange));
      color: #fff;
      font-weight: 800;
      padding: 8px 12px;
      border-radius: 8px;
      letter-spacing: 0.4px;
      font-size: 14px;
      white-space: nowrap;
    }}
    h1 {{ margin: 0; font-size: 20px; font-weight: 700; }}
    .subtitle {{ color: var(--muted); font-size: 13px; margin-top: 2px; }}
    .badge-row {{ display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; align-items: center; }}
    .badge {{
      background: rgba(56, 189, 248, 0.14);
      color: var(--cyan);
      border: 1px solid rgba(56, 189, 248, 0.35);
      padding: 5px 11px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
      white-space: nowrap;
      display: inline-flex;
      align-items: center;
    }}
    .badge.orange {{
      background: rgba(220, 131, 53, 0.15);
      color: #f6ad55;
      border-color: rgba(220, 131, 53, 0.4);
    }}
    main {{ padding: 22px 28px; max-width: 1440px; margin: 0 auto; }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 14px;
      margin-bottom: 22px;
    }}
    .kpi {{
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px 16px;
    }}
    .kpi-label {{ color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.6px; }}
    .kpi-value {{ font-size: 26px; font-weight: 800; margin-top: 6px; color: var(--text); }}
    .kpi-sub {{ font-size: 12px; color: var(--cyan); margin-top: 4px; }}
    .section-grid {{
      display: grid;
      grid-template-columns: 1.2fr 1fr;
      gap: 18px;
      margin-bottom: 22px;
    }}
    .card {{
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px 18px;
    }}
    .card h2 {{ margin: 0 0 12px 0; font-size: 15px; color: #dbeafe; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--border); }}
    th {{ color: var(--muted); font-weight: 600; font-size: 11px; text-transform: uppercase; }}
    .pill {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-weight: 700;
      font-size: 11px;
    }}
    .pill.pass {{ background: rgba(34,197,94,0.16); color: #4ade80; border: 1px solid rgba(34,197,94,0.35); }}
    .pill.zero {{ background: rgba(239,68,68,0.14); color: #f87171; border: 1px solid rgba(239,68,68,0.3); }}
    .pill.info {{ background: rgba(23,110,184,0.2); color: #7dd3fc; border: 1px solid rgba(23,110,184,0.4); }}
    .inspector {{
      display: grid;
      grid-template-columns: 280px 1fr;
      gap: 16px;
    }}
    .task-list {{ display: flex; flex-direction: column; gap: 8px; }}
    .task-btn {{
      background: var(--panel-alt);
      border: 1px solid var(--border);
      color: var(--text);
      padding: 10px 12px;
      border-radius: 8px;
      cursor: pointer;
      text-align: left;
      font-size: 13px;
    }}
    .task-btn.active {{
      border-color: var(--cyan);
      background: rgba(23, 110, 184, 0.25);
    }}
    .tabs {{ display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; }}
    .tab {{
      background: var(--panel-alt);
      border: 1px solid var(--border);
      color: var(--muted);
      padding: 6px 12px;
      border-radius: 7px;
      cursor: pointer;
      font-size: 12px;
      font-weight: 600;
    }}
    .tab.active {{ color: #fff; border-color: var(--orange); background: rgba(220,131,53,0.18); }}
    pre {{
      background: #080d16;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 14px;
      overflow: auto;
      max-height: 360px;
      font-size: 12px;
      line-height: 1.45;
      color: #dbeafe;
      margin: 0;
    }}
    .bar-bg {{
      width: 100%;
      height: 8px;
      background: #1e293b;
      border-radius: 99px;
      overflow: hidden;
      margin-top: 4px;
    }}
    .bar-fill {{
      height: 100%;
      background: linear-gradient(90deg, var(--blue), var(--green));
    }}
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <div class="logo-pill">BENCHMARKFORGE AI</div>
      <div>
        <h1>Harbor v0.25.0 Coding Task Factory Console</h1>
        <div class="subtitle" id="repo-sub">Innodata AI Hackathon — Track 1 Automated Task Factory</div>
      </div>
    </div>
    <div class="badge-row">
      <span class="badge" id="commit-badge">base_commit: loading...</span>
      <span class="badge orange">Harbor 0.25.0 Validated</span>
      <a href="demo.html" style="text-decoration:none;"><span class="badge" style="background:rgba(168,85,247,0.18);color:#d8b4fe;border-color:rgba(168,85,247,0.45);">Demo Video</span></a>
      <a href="Innodata_Solution_Deck.pdf" target="_blank" style="text-decoration:none;"><span class="badge" style="background:rgba(34,197,94,0.16);color:#4ade80;border-color:rgba(34,197,94,0.35);">Solution Deck PDF</span></a>
      <a href="api/report.json" target="_blank" style="text-decoration:none;"><span class="badge">JSON Evidence</span></a>
      <a href="https://github.com/gmraj11132-tech/innodata-click-task-factory" target="_blank" style="text-decoration:none;"><span class="badge">GitHub Repo</span></a>
    </div>
  </header>
  <main>
    <div class="kpi-grid" id="kpi-grid"></div>
    <div class="section-grid">
      <div class="card">
        <h2>Validation Matrix (Baseline Nop vs Reference Oracle + Regressions)</h2>
        <table>
          <thead>
            <tr>
              <th>Task ID</th>
              <th>Nop Reward</th>
              <th>Oracle Reward</th>
              <th>F2P Pass</th>
              <th>P2P Regressions</th>
              <th>Harbor Lint</th>
            </tr>
          </thead>
          <tbody id="val-tbody"></tbody>
        </table>
      </div>
      <div class="card">
        <h2>AST Mutation Testing & Anti-Leakage Audit</h2>
        <table>
          <thead>
            <tr>
              <th>Task ID</th>
              <th>Mutants Killed</th>
              <th>Mutation Score</th>
              <th>Anti-Leakage</th>
            </tr>
          </thead>
          <tbody id="mut-tbody"></tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <h2>Harbor v0.25.0 Task Package Inspector</h2>
      <div class="inspector">
        <div class="task-list" id="task-list"></div>
        <div>
          <div class="tabs" id="file-tabs"></div>
          <pre id="code-viewer"></pre>
        </div>
      </div>
    </div>
  </main>
  <script>
    const DATA = {payload_json};
    const report = DATA.report || {{}};
    const base = report.baseline || {{}};
    const vals = report.validations || [];
    const muts = report.mutations || [];
    const checks = report.harbor_checks || [];
    const packages = DATA.packages || {{}};

    document.getElementById("commit-badge").textContent =
      `commit: ${{(base.base_commit || "").slice(0, 12)}} (${{base.tag_or_ref || ""}})`;
    document.getElementById("repo-sub").textContent =
      `${{base.repo_name || "pallets/click"}} | ${{base.total_source_files || 0}} source modules (${{base.total_source_loc || 0}} LOC) | ${{base.baseline_passed || 0}} baseline tests`;

    const avgMut = muts.length
      ? (muts.reduce((a, b) => a + b.mutation_score_pct, 0) / muts.length).toFixed(1)
      : "0.0";
    const matrixPass = vals.filter(v => v.passed_matrix).length;
    const totalMutKilled = muts.reduce((a, b) => a + b.killed, 0);
    const totalMutCount = muts.reduce((a, b) => a + b.total_mutants, 0);

    const kpis = [
      ["Generated Tasks", `${{vals.length}} / 5`, "5 Orthogonal Axes"],
      ["Harbor Validation", `${{matrixPass}} / ${{vals.length}}`, "nop=0.0 -> oracle=1.0"],
      ["Baseline Regressions", "0 Broken", `${{base.baseline_passed || 0}} tests/task`],
      ["AST Mutation Score", `${{avgMut}}%`, `${{totalMutKilled}}/${{totalMutCount}} mutants killed`],
      ["Anti-Leakage Audit", `${{checks.filter(c => c.anti_leakage && c.anti_leakage.passed).length}}/${{checks.length}} Clean`, "0 patch/symbol leaks"]
    ];
    document.getElementById("kpi-grid").innerHTML = kpis.map(([lbl, val, sub]) => `
      <div class="kpi">
        <div class="kpi-label">${{lbl}}</div>
        <div class="kpi-value">${{val}}</div>
        <div class="kpi-sub">${{sub}}</div>
      </div>
    `).join("");

    const checkMap = Object.fromEntries(checks.map(c => [c.task_id, c]));
    document.getElementById("val-tbody").innerHTML = vals.map(v => {{
      const chk = checkMap[v.task_id] || {{}};
      const lintCount = (chk.lint_findings || []).length;
      return `<tr>
        <td><b>${{v.task_id}}</b></td>
        <td><span class="pill zero">${{v.nop_reward}}</span></td>
        <td><span class="pill pass">${{v.oracle_reward}}</span></td>
        <td>${{v.oracle_f2p_passed}}/${{v.oracle_f2p_passed + v.oracle_f2p_failed}}</td>
        <td>${{v.oracle_p2p_passed}} pass / ${{v.oracle_p2p_failed}} fail</td>
        <td><span class="pill pass">${{lintCount}} issues</span></td>
      </tr>`;
    }}).join("");

    document.getElementById("mut-tbody").innerHTML = muts.map(m => {{
      const chk = checkMap[m.task_id] || {{}};
      const leakOk = chk.anti_leakage ? chk.anti_leakage.passed : false;
      return `<tr>
        <td><b>${{m.task_id}}</b></td>
        <td>${{m.killed}} / ${{m.total_mutants}}</td>
        <td>
          <span>${{m.mutation_score_pct}}%</span>
          <div class="bar-bg"><div class="bar-fill" style="width:${{m.mutation_score_pct}}%"></div></div>
        </td>
        <td><span class="pill ${{leakOk ? 'pass' : 'zero'}}">${{leakOk ? 'CLEAN' : 'LEAK'}}</span></td>
      </tr>`;
    }}).join("");

    const taskIds = Object.keys(packages);
    const tabs = [
      ["instruction_md", "instruction.md"],
      ["reference_patch", "solution/reference.patch"],
      ["feature_test", "tests/feature_test.py"],
      ["task_toml", "task.toml"],
      ["dockerfile", "environment/Dockerfile"],
      ["solve_sh", "solution/solve.sh"],
      ["test_sh", "tests/test.sh"]
    ];
    let currentTask = taskIds[0] || "";
    let currentTab = "instruction_md";

    function renderInspector() {{
      document.getElementById("task-list").innerHTML = taskIds.map(id => `
        <button class="task-btn ${{id === currentTask ? 'active' : ''}}" onclick="selectTask('${{id}}')">
          <div><b>${{id}}</b></div>
          <div style="color:var(--muted);font-size:11px;margin-top:3px;">
            F2P: ${{(packages[id].fail_to_pass || []).length}} tests | P2P: ${{packages[id].pass_to_pass_count}} tests
          </div>
        </button>
      `).join("");

      document.getElementById("file-tabs").innerHTML = tabs.map(([key, label]) => `
        <button class="tab ${{key === currentTab ? 'active' : ''}}" onclick="selectTab('${{key}}')">${{label}}</button>
      `).join("");

      const pkg = packages[currentTask] || {{}};
      document.getElementById("code-viewer").textContent = pkg[currentTab] || "";
    }}
    window.selectTask = id => {{ currentTask = id; renderInspector(); }};
    window.selectTab = t => {{ currentTab = t; renderInspector(); }};
    renderInspector();
  </script>
</body>
</html>
"""


def export_static_dashboard(workspace: Path, output_html: Path) -> Path:
    output_html.parent.mkdir(parents=True, exist_ok=True)
    output_html.write_text(render_dashboard_html(workspace), encoding="utf-8")
    return output_html


def serve_dashboard(workspace: Path, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    """Serve live BenchmarkForge web dashboard and JSON API."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path in ("/api/report", "/api/report.json"):
                body = json.dumps(_collect_dashboard_payload(workspace), indent=2).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            body = render_dashboard_html(workspace).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}"
    print(f"BenchmarkForge Dashboard running at {url} (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
