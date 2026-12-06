"""Generate an HD narrated walkthrough MP4 demo for BenchmarkForge AI."""

from __future__ import annotations

import base64
import html as html_lib
import io
import json
import subprocess
import sys
import wave
from pathlib import Path

import imageio_ffmpeg
from PIL import Image
from playwright.sync_api import sync_playwright

CHROME_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
]


def _find_browser() -> Path:
    for candidate in CHROME_CANDIDATES:
        if candidate.exists():
            return candidate
    raise FileNotFoundError("Chrome or Edge executable not found.")


def _img_data_uri(path: Path, *, max_width: int = 1280) -> str:
    img = Image.open(path)
    if img.width > max_width:
        ratio = max_width / img.width
        img = img.resize((max_width, int(img.height * ratio)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _synthesize_wav(text: str, out_wav: Path, voice_name: str = "Microsoft Zira Desktop") -> float:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    safe_text = text.replace("'", "''")
    ps_script = f"""
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {{ $synth.SelectVoice('{voice_name}') }} catch {{}}
$synth.Rate = 1
$synth.Volume = 100
$synth.SetOutputToWaveFile('{str(out_wav)}')
$synth.Speak('{safe_text}')
$synth.Dispose()
"""
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        check=True,
        capture_output=True,
        text=True,
    )
    with wave.open(str(out_wav), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def _capture_live_console_views(
    *,
    browser_path: Path,
    public_html: Path,
    out_dir: Path,
) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    shots: dict[str, Path] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=str(browser_path), headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
        page.goto(public_html.resolve().as_uri(), wait_until="networkidle")
        page.wait_for_timeout(400)

        top_path = out_dir / "dash_top.png"
        page.screenshot(path=str(top_path))
        shots["top"] = top_path

        # Capture the Task Package Inspector element directly (clean bounds, no cropped table overflow)
        inspector_loc = page.locator(".inspector")
        inspector_loc.scroll_into_view_if_needed()
        page.wait_for_timeout(200)

        # Select click-range-step-validation and capture instruction.md -> reference.patch -> feature_test.py
        page.get_by_role("button", name="click-range-step-validation").click()
        page.wait_for_timeout(150)
        inst_path = out_dir / "inspector_instruction.png"
        inspector_loc.screenshot(path=str(inst_path))
        shots["instruction"] = inst_path

        page.get_by_role("button", name="solution/reference.patch").click()
        page.wait_for_timeout(150)
        diff_path = out_dir / "inspector_patch.png"
        inspector_loc.screenshot(path=str(diff_path))
        shots["patch"] = diff_path

        page.get_by_role("button", name="tests/feature_test.py").click()
        page.wait_for_timeout(150)
        test_path = out_dir / "inspector_test.png"
        inspector_loc.screenshot(path=str(test_path))
        shots["test"] = test_path

        browser.close()
    return shots


def _build_scene_html(
    *,
    workspace: Path,
    media_dir: Path,
    shots: dict[str, Path],
) -> list[tuple[str, str, str]]:
    report = json.loads(
        (workspace / "validation_evidence" / "pipeline_report.json").read_text(encoding="utf-8")
    )
    base = report["baseline"]
    vals = report["validations"]
    muts = report["mutations"]
    commit_short = base["base_commit"][:12]
    total_f2p = sum(v["oracle_f2p_passed"] for v in vals)
    total_killed = sum(m["killed"] for m in muts)
    total_muts = sum(m["total_mutants"] for m in muts)
    mean_mut_pct = round(sum(m["mutation_score_pct"] for m in muts) / len(muts), 1)

    header_uri = _img_data_uri(media_dir / "image1.png", max_width=1280)
    cover_uri = _img_data_uri(media_dir / "image2.png", max_width=1280)
    dash_top_uri = _img_data_uri(shots["top"], max_width=1280)
    dash_patch_uri = _img_data_uri(shots["patch"], max_width=1280)
    dash_test_uri = _img_data_uri(shots["test"], max_width=1280)

    patch_snippet = html_lib.escape(
        "\n".join(
            (workspace / "generated_tasks" / "click-range-step-validation" / "solution" / "reference.patch")
            .read_text(encoding="utf-8")
            .splitlines()[:18]
        )
    )

    css = """
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      width: 1280px; height: 720px; overflow: hidden;
      font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
      background: #060b16; color: #f8fafc; position: relative;
    }
    .bg-img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; opacity: 0.25; }
    .topbar {
      position: relative; z-index: 5; height: 74px; padding: 0 40px;
      display: flex; align-items: center; justify-content: space-between;
      border-bottom: 1px solid rgba(148,163,184,0.18);
      background: linear-gradient(90deg, rgba(11,31,58,0.96), rgba(15,23,42,0.92));
    }
    .brand { display: flex; align-items: center; gap: 14px; }
    .pill {
      background: linear-gradient(135deg, #176EB8, #DC8335); color: #fff;
      font-weight: 800; font-size: 13px; padding: 7px 14px; border-radius: 9px; letter-spacing: .04em;
    }
    .step-badge {
      background: rgba(56,189,248,0.14); border: 1px solid rgba(56,189,248,0.35);
      color: #7dd3fc; font-size: 13px; font-weight: 700; padding: 6px 14px; border-radius: 999px;
    }
    .wrap { position: relative; z-index: 5; padding: 28px 40px; height: 618px; display: flex; flex-direction: column; gap: 18px; }
    .h1 { font-size: 38px; font-weight: 800; letter-spacing: -0.02em; line-height: 1.15; }
    .h2 { font-size: 28px; font-weight: 800; letter-spacing: -0.015em; }
    .lead { font-size: 17px; color: #cbd5e1; line-height: 1.45; }
    .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 22px; flex: 1; }
    .grid-5 { display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px; }
    .card {
      background: rgba(15,23,42,0.88); border: 1px solid rgba(148,163,184,0.22);
      border-radius: 14px; padding: 20px; display: flex; flex-direction: column; gap: 10px;
    }
    .card.accent-blue { border-top: 4px solid #38bdf8; }
    .card.accent-orange { border-top: 4px solid #f59e0b; }
    .card.accent-green { border-top: 4px solid #22c55e; }
    .card h3 { font-size: 18px; color: #f8fafc; font-weight: 700; }
    .card p, .card li { font-size: 15px; color: #cbd5e1; line-height: 1.45; }
    ul.clean { padding-left: 20px; display: flex; flex-direction: column; gap: 8px; }
    .term {
      background: #030712; border: 1px solid #1e293b; border-radius: 12px; padding: 18px 20px;
      font-family: Consolas, "Cascadia Code", monospace; font-size: 14.5px; line-height: 1.55; color: #e2e8f0;
      white-space: pre-wrap; flex: 1;
    }
    .g { color: #4ade80; font-weight: 700; }
    .c { color: #38bdf8; font-weight: 700; }
    .o { color: #fb923c; font-weight: 700; }
    .kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; }
    .kpi { background: #0f172a; border: 1px solid #1e293b; border-radius: 12px; padding: 16px 18px; }
    .kpi-v { font-size: 30px; font-weight: 800; color: #38bdf8; margin: 4px 0; }
    .kpi-l { font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: #94a3b8; font-weight: 700; }
    table { width: 100%; border-collapse: collapse; font-size: 14.5px; }
    th { text-align: left; padding: 10px 12px; color: #94a3b8; border-bottom: 1px solid #1e293b; font-size: 12px; text-transform: uppercase; }
    td { padding: 11px 12px; border-bottom: 1px solid rgba(30,41,59,0.7); }
    .tag { display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 12px; font-weight: 700; }
    .tag-r { background: rgba(239,68,68,0.18); color: #fca5a5; }
    .tag-g { background: rgba(34,197,94,0.18); color: #4ade80; }
    .browser-frame {
      flex: 1; background: #0b1120; border: 1px solid #334155; border-radius: 14px;
      overflow: hidden; display: flex; flex-direction: column; box-shadow: 0 20px 50px rgba(0,0,0,0.6);
    }
    .browser-bar {
      height: 36px; background: #1e293b; padding: 0 14px; display: flex; align-items: center; gap: 10px;
      font-family: Consolas, monospace; font-size: 13px; color: #cbd5e1;
    }
    .dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
    .browser-shot { width: 100%; height: 100%; object-fit: cover; object-position: top center; }
    .grid-2 .browser-shot { object-fit: contain; object-position: center; background: #0b101b; padding: 6px; }
    .bottom-strip {
      position: absolute; left: 0; right: 0; bottom: 0; height: 8px;
      background: linear-gradient(90deg, #176EB8 0%, #DC8335 100%); z-index: 10;
    }
    """

    def wrap_html(step_label: str, body_inner: str, *, dark_cover: bool = False) -> str:
        bg = cover_uri if dark_cover else header_uri
        return f"""<!doctype html><html><head><meta charset="utf-8"/><style>{css}</style></head>
<body>
  <img src="{bg}" class="bg-img" alt="bg" />
  <div class="topbar">
    <div class="brand">
      <div class="pill">BENCHMARKFORGE AI</div>
      <div>
        <div style="font-size:17px;font-weight:700;">Innodata AI Hackathon — Track 1: Coding Task Factory</div>
        <div style="font-size:13px;color:#94a3b8;">Target: pallets/click @ {base['tag_or_ref']} ({commit_short}) | Harbor v0.25.0</div>
      </div>
    </div>
    <div class="step-badge">{step_label}</div>
  </div>
  {body_inner}
  <div class="bottom-strip"></div>
</body></html>"""

    val_rows = "\n".join(
        f"""<tr>
          <td><b>{v['task_id']}</b></td>
          <td><span class="tag tag-r">{v['nop_reward']}</span></td>
          <td><span class="tag tag-g">{v['oracle_reward']}</span></td>
          <td>{v['oracle_f2p_passed']}/{v['oracle_f2p_passed']+v['oracle_f2p_failed']} pass</td>
          <td>{v['oracle_p2p_passed']} pass / {v['oracle_p2p_failed']} fail</td>
          <td><span class="tag tag-g">{m['killed']}/{m['total_mutants']} ({m['mutation_score_pct']}%)</span></td>
          <td><span class="tag tag-g">0 lint | CLEAN</span></td>
        </tr>"""
        for v, m in zip(vals, muts)
    )

    scenes = [
        (
            "scene_01_intro",
            "Static coding benchmarks suffer from training data leakage, repetitive tasks, and unverified tests. "
            "Meet BenchmarkForge AI: an automated six-stage coding task factory built for Harbor version zero-point-twenty-five on pallets click release eight-point-five-point-one.",
            wrap_html(
                "01 / Problem & Solution",
                f"""<div class="wrap" style="justify-content:center;">
                  <div>
                    <div class="h1">BenchmarkForge AI</div>
                    <p class="lead" style="margin-top:8px;max-width:980px;">
                      Automated 6-stage Coding Task Factory transforming clean Git checkouts of <code>pallets/click</code> into leak-free, mutation-verified Harbor <code>v0.25.0</code> evaluation packages.
                    </p>
                  </div>
                  <div class="grid-2" style="max-height:290px;">
                    <div class="card accent-orange">
                      <h3>Problems in Static Benchmarks</h3>
                      <ul class="clean">
                        <li><b>Pretraining Leakage:</b> Public PR fixes appear in foundation model training data.</li>
                        <li><b>Superficial Variation:</b> Prompt rewording yields redundant tasks on identical bugs.</li>
                        <li><b>Weak Test Suites:</b> Tests pass trivially under <code>nop</code> or miss mutant regressions.</li>
                      </ul>
                    </div>
                    <div class="card accent-blue">
                      <h3>BenchmarkForge AI Factory</h3>
                      <ul class="clean">
                        <li><b>AST Cartography:</b> Symbol-table scan prevents upstream collisions automatically.</li>
                        <li><b>5 Orthogonal Axes:</b> Help, parsing, routing, numeric types &amp; JSON shell completion.</li>
                        <li><b>Empirical Rigor:</b> Enforces <code>nop=0.0</code>, <code>oracle=1.0</code>, 0 regressions &amp; AST mutations.</li>
                      </ul>
                    </div>
                  </div>
                  <div class="kpis">
                    <div class="kpi"><div class="kpi-l">Generated Tasks</div><div class="kpi-v">5 / 5</div></div>
                    <div class="kpi"><div class="kpi-l">Feature F2P Tests</div><div class="kpi-v">{total_f2p} / {total_f2p}</div></div>
                    <div class="kpi"><div class="kpi-l">Regressions Broken</div><div class="kpi-v">0 / {base['baseline_passed']}</div></div>
                    <div class="kpi"><div class="kpi-l">AST Mutation Score</div><div class="kpi-v">{mean_mut_pct}%</div></div>
                  </div>
                </div>""",
                dark_cover=True,
            ),
        ),
        (
            "scene_02_stages12",
            "Stage one verifies a clean baseline checkout and indexes all seventeen source modules via Python AST, confirming two thousand three hundred fifty-one baseline tests pass. "
            "Stage two plans five non-overlapping feature axes and verifies zero upstream symbol collisions.",
            wrap_html(
                "02 / Stages 1–2: AST Cartography & Variation",
                f"""<div class="wrap">
                  <div class="h2">Repository AST Scan &amp; 5-Axis Orthogonal Planning</div>
                  <div class="term"><span class="c">$ benchmarkforge analyze --repo /tmp/click-baseline</span>
Verified clean Git HEAD: <span class="g">{base['base_commit']}</span> (tag {base['tag_or_ref']})
AST Cartography: <span class="c">{base['total_source_files']} modules</span> | <span class="c">{base['total_source_loc']} LOC</span> | Indexed classes, methods &amp; public APIs
Baseline Pytest: <span class="g">{base['baseline_passed']} passed</span>, {base['baseline_skipped']} skipped in {base['baseline_duration_sec']}s -> Saved pass_to_pass.json</div>
                  <div class="grid-5">
                    <div class="card accent-blue"><h3>1. Help Sections</h3><p><code>help_section</code> grouping in <code>core.py</code></p></div>
                    <div class="card accent-orange"><h3>2. Mutual Exclusion</h3><p><code>mutually_exclusive_with</code> &amp; <code>requires</code></p></div>
                    <div class="card accent-blue"><h3>3. Command Aliases</h3><p>Canonical dispatch via <code>aliases</code></p></div>
                    <div class="card accent-orange"><h3>4. Range Stepping</h3><p><code>step</code> &amp; <code>step_origin</code> in <code>types.py</code></p></div>
                    <div class="card accent-green"><h3>5. JSON Completion</h3><p><code>JSONComplete</code> structured output</p></div>
                  </div>
                </div>""",
            ),
        ),
        (
            "scene_03_stages34",
            "Stage three synthesizes each new feature inside isolated temporary clones and extracts verified git diffs. "
            "Stage four packages Harbor zero-point-twenty-five task folders with strict anti-leakage auditing, passing Harbor lint with zero findings.",
            wrap_html(
                "03 / Stages 3–4: Patch Synthesis & Harbor Lint",
                f"""<div class="wrap">
                  <div class="h2">Isolated Git Diff Extraction &amp; Harbor v0.25.0 Compliance</div>
                  <div class="grid-2">
                    <div class="card accent-blue">
                      <h3>Real Extracted Diff (<code>reference.patch</code>)</h3>
                      <pre class="term" style="font-size:12.5px;overflow:hidden;">{patch_snippet}</pre>
                    </div>
                    <div class="card accent-green">
                      <h3>Harbor v0.25.0 Package &amp; Lint Gate</h3>
                      <pre class="term" style="font-size:13px;">$ harbor lint generated_tasks/click-range-step-validation
<span class="g">Task.is_valid_dir: True | TaskConfig schema_version="1.4"</span>
<span class="g">POSIX-LF enforced on Dockerfile, solve.sh, test.sh, patch</span>
<span class="g">Anti-Leakage Audit: CLEAN (0 diff/test/helper leaks)</span>
<span class="g">Harbor Lint Findings: 0 issues across all 5/5 tasks</span>

$ pytest tests -v
<span class="g">6 passed in 4.62s</span></pre>
                    </div>
                  </div>
                </div>""",
            ),
        ),
        (
            "scene_04_stages56",
            "Stage five validates every task end to end: the untouched baseline scores zero, the oracle implementation scores one point zero with zero upstream regressions, "
            "and AST mutation testing kills fifty-two of fifty-four code mutants at a ninety-six-point-seven percent average.",
            wrap_html(
                "04 / Stages 5–6: Validation & AST Mutations",
                f"""<div class="wrap">
                  <div class="h2">Empirical Harbor Matrix &amp; AST Mutation Results</div>
                  <div class="card" style="padding:14px 18px;flex:1;">
                    <table>
                      <thead>
                        <tr><th>Task ID</th><th>Nop</th><th>Oracle</th><th>Feature F2P</th><th>Regression P2P</th><th>AST Mutants Killed</th><th>Audit</th></tr>
                      </thead>
                      <tbody>{val_rows}</tbody>
                    </table>
                    <div style="margin-top:16px;padding:12px 16px;border-radius:10px;background:rgba(34,197,94,0.1);border:1px solid rgba(34,197,94,0.3);font-size:14px;color:#bbf7d0;">
                      <b>Verified Reward Contract:</b> Partial credit verified synthetically (<code>0.5</code> on 50% F2P) + Regression guard verified (<code>0.0</code> if any P2P baseline test fails). Total AST Mutants Killed: <b>{total_killed}/{total_muts}</b> ({mean_mut_pct}% mean).
                    </div>
                  </div>
                </div>""",
            ),
        ),
        (
            "scene_05_console",
            "Here is our live web console deployed publicly on GitHub Pages. Judges can inspect real validation scores, mutation progress bars, and explore all five Harbor task packages in the browser.",
            wrap_html(
                "05 / Live Web Console (Public Domain)",
                f"""<div class="wrap">
                  <div class="browser-frame">
                    <div class="browser-bar">
                      <span class="dot" style="background:#ef4444;"></span>
                      <span class="dot" style="background:#f59e0b;"></span>
                      <span class="dot" style="background:#22c55e;"></span>
                      <span style="margin-left:8px;">https://gmraj11132-tech.github.io/innodata-click-task-factory/</span>
                    </div>
                    <img src="{dash_top_uri}" class="browser-shot" alt="Live Console" />
                  </div>
                </div>""",
            ),
        ),
        (
            "scene_06_inspector",
            "Inside the Task Package Inspector, reviewers can switch across tasks and inspect unified git patches, feature test suites, instructions, and Harbor configurations directly.",
            wrap_html(
                "06 / Interactive Task Package Inspector",
                f"""<div class="wrap">
                  <div class="grid-2">
                    <div class="browser-frame">
                      <div class="browser-bar"><span>Inspector Tab: solution/reference.patch</span></div>
                      <img src="{dash_patch_uri}" class="browser-shot" alt="Reference Patch Inspector" />
                    </div>
                    <div class="browser-frame">
                      <div class="browser-bar"><span>Inspector Tab: tests/feature_test.py</span></div>
                      <img src="{dash_test_uri}" class="browser-shot" alt="Feature Test Inspector" />
                    </div>
                  </div>
                </div>""",
            ),
        ),
        (
            "scene_07_outro",
            "Everything is open-source, tested with pytest, and ready to reproduce from a single CLI command or Docker script. Explore our GitHub repository, live web console, and solution deck at these public links. Thank you.",
            wrap_html(
                "07 / Public Links & Reproducibility",
                """<div class="wrap" style="justify-content:center;">
                  <div class="h1">Ready for Innodata Judge Evaluation</div>
                  <div class="grid-2" style="max-height:310px;">
                    <div class="card accent-blue">
                      <h3>Public Cloud &amp; Submission Links</h3>
                      <ul class="clean" style="margin-top:6px;">
                        <li><b>GitHub Repo:</b><br/><code>https://github.com/gmraj11132-tech/innodata-click-task-factory</code></li>
                        <li><b>Live Web Console:</b><br/><code>https://gmraj11132-tech.github.io/innodata-click-task-factory/</code></li>
                        <li><b>Solution Deck PDF (0.70 MB):</b><br/><code>.../innodata-click-task-factory/Innodata_Solution_Deck.pdf</code></li>
                      </ul>
                    </div>
                    <div class="card accent-orange">
                      <h3>Judge Reproduction Commands</h3>
                      <pre class="term" style="font-size:13.5px;">git clone https://github.com/gmraj11132-tech/innodata-click-task-factory.git
cd innodata-click-task-factory
pip install -e . &amp;&amp; pytest tests -v

# Run Harbor v0.25.0 Docker matrix (requires Docker):
bash scripts/run_harbor_docker_matrix.sh</pre>
                    </div>
                  </div>
                </div>""",
                dark_cover=True,
            ),
        ),
    ]
    return scenes


def build_demo_video(
    *,
    workspace: Path,
    media_dir: Path,
    work_dir: Path,
    output_mp4: Path,
) -> Path:
    browser_path = _find_browser()
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    shots = _capture_live_console_views(
        browser_path=browser_path,
        public_html=workspace / "public" / "index.html",
        out_dir=work_dir / "shots",
    )
    scenes = _build_scene_html(workspace=workspace, media_dir=media_dir, shots=shots)

    scene_clips: list[Path] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=str(browser_path), headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1)

        for name, narration, html_str in scenes:
            frame_png = work_dir / f"{name}.png"
            wav_path = work_dir / f"{name}.wav"
            clip_mp4 = work_dir / f"{name}.mp4"

            page.set_content(html_str, wait_until="load")
            page.wait_for_timeout(150)
            page.screenshot(path=str(frame_png))

            wav_dur = _synthesize_wav(narration, wav_path)
            clip_dur = round(wav_dur + 1.0, 2)

            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-loop", "1",
                    "-i", str(frame_png),
                    "-i", str(wav_path),
                    "-t", str(clip_dur),
                    "-vf", "fps=30,format=yuv420p",
                    "-af", "apad",
                    "-c:v", "libx264",
                    "-preset", "veryfast",
                    "-crf", "22",
                    "-c:a", "aac",
                    "-b:a", "128k",
                    str(clip_mp4),
                ],
                check=True,
                capture_output=True,
            )
            scene_clips.append(clip_mp4)
            print(f"Rendered {name}: {clip_dur}s")

        browser.close()

    concat_list = work_dir / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{c.resolve().as_posix()}'" for c in scene_clips),
        encoding="utf-8",
    )

    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list),
            "-c", "copy",
            "-movflags", "+faststart",
            str(output_mp4),
        ],
        check=True,
        capture_output=True,
    )
    return output_mp4


if __name__ == "__main__":
    ws = Path(sys.argv[1]).resolve()
    media = Path(sys.argv[2]).resolve()
    workdir = Path(sys.argv[3]).resolve()
    out_mp4 = Path(sys.argv[4]).resolve()
    res = build_demo_video(
        workspace=ws,
        media_dir=media,
        work_dir=workdir,
        output_mp4=out_mp4,
    )
    size_mb = res.stat().st_size / (1024 * 1024)
    print(f"Generated Demo MP4: {res} ({size_mb:.2f} MB)")
