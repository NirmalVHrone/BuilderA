"""Run every backend test suite.

    cd backend && uv run python tests/run_all.py            # all suites
    cd backend && uv run python tests/run_all.py phase2 mcp # suites whose name contains these words

Suites use a scripted chat model (tests/fakemodel.py): no API keys or network needed, except phase3 (downloads the
small embedding model once) and the optional real-plugin check in folder_test (only if you clone
https://github.com/anthropics/claude-plugins-official into $AB_TEST_TMP/cc-official).
Each suite prints PASS/FAIL lines; this runner starts the helper servers they need and summarises the results.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

TESTS = Path(__file__).resolve().parent
BACKEND = TESTS.parent
SUITES = [
    "phase1_test",   # traces, cost, versions, evals
    "phase2_test",   # guardrails, approvals
    "phase3_test",   # semantic search, crawl, refresh
    "phase4_test",   # public API, widget, MCP server, triggers (needs the live server below)
    "phase5a_test",  # memory, structured output
    "phase5b_test",  # workflows
    "phase6_test",   # sign-in, roles, secrets, network policy
    "phase7_test",   # Notion, Confluence, Slack (local mocks)
    "builder_test",  # Builder Assistant + approvals
    "plugin_test",   # plugins: install, update, export, disable, uninstall
    "folder_test",   # folder / Claude Code plugins
    "mcp_test",      # MCP tools in agents
]


def prepare(tmp: Path) -> None:
    shutil.copytree(TESTS / "fixtures" / "site", tmp / "site")
    plugin = tmp / "cc-plugin"
    shutil.copytree(TESTS / "fixtures" / "cc-plugin", plugin)
    mcp = plugin / "code-helper" / ".mcp.json"
    mcp.write_text(mcp.read_text().replace("PYTHON_BIN", sys.executable))
    with zipfile.ZipFile(tmp / "code-helper.zip", "w") as z:
        for f in (plugin / "code-helper").rglob("*"):
            if f.is_file():
                z.write(f, f.relative_to(plugin))


def start(cmd: list[str], cwd: Path, env: dict, log: Path) -> subprocess.Popen:
    return subprocess.Popen(cmd, cwd=cwd, env=env, stdout=open(log, "w"), stderr=subprocess.STDOUT)


def wait_port(port: int, timeout: float = 30) -> None:
    import socket

    end = time.time() + timeout
    while time.time() < end:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.3)
    raise RuntimeError(f"helper server on port {port} did not start")


def main() -> int:
    wanted = [a for a in sys.argv[1:] if not a.startswith("-")]
    suites = [s for s in SUITES if not wanted or any(w in s for w in wanted)]
    tmp = Path(tempfile.mkdtemp(prefix="ab-tests-"))
    env = {**os.environ, "AB_TEST_TMP": str(tmp), "PYTHONUNBUFFERED": "1"}
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        env.pop(k, None)  # suites set their own dummy keys; never call real providers from tests
    prepare(tmp)
    helpers = [
        start([sys.executable, str(TESTS / "fixtures" / "demo_mcp.py"), "streamable-http"], tmp, env, tmp / "mcp_http.log"),  # :8931
        start([sys.executable, "-m", "http.server", "8955"], tmp / "site", env, tmp / "site.log"),  # :8955
        start([sys.executable, str(TESTS / "launch_p4.py")], BACKEND, {**env, "PORT": "8771"}, tmp / "p4.log"),  # :8771
    ]
    rows, failed = [], 0
    try:
        for port in (8931, 8955, 8771):
            wait_port(port, 60)
        for name in suites:
            t0 = time.time()
            try:
                out = subprocess.run([sys.executable, str(TESTS / f"{name}.py")], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=900)
                text = out.stdout + out.stderr
            except subprocess.TimeoutExpired as exc:
                text = (exc.stdout or "") + "\nTIMEOUT"
            passes = [line for line in text.splitlines() if line.startswith("PASS")]
            fails = [line for line in text.splitlines() if line.startswith("FAIL")]
            crashed = "Traceback" in text and not passes and not fails or "TIMEOUT" in text
            # mcp_test reports results as lines rather than PASS/FAIL
            if name == "mcp_test":
                ok = "test call: {'result': '3'}" in text and "All done." in text
                passes, fails, crashed = (["ok"], [], False) if ok else ([], ["mcp suite"], False)
            if fails or crashed:
                failed += 1
            rows.append((name, len(passes), len(fails), time.time() - t0, fails[:3] or (["crashed — see output"] if crashed else [])))
            print(f"{name:14} pass={len(passes):<3} fail={len(fails):<2} {time.time() - t0:5.0f}s {'  '.join(fails[:3])}", flush=True)
            if crashed:
                print("\n".join(text.splitlines()[-15:]))
    finally:
        for h in helpers:
            h.terminate()
    total = sum(r[1] for r in rows)
    print(f"\n{len(rows) - failed}/{len(rows)} suites green, {total} checks passed. Temp files: {tmp}")
    if not failed:
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
