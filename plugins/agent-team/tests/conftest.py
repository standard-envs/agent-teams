"""Shared fixtures: a throwaway Postgres cluster for the Postgres store's tests.

The cluster is made with initdb in a temp folder, listens on a unix socket only, and is removed
after the session. Tests that need it skip when no Postgres server binaries are installed (they
never touch the team's real database)."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def pg_bin() -> Path | None:
    found = shutil.which("initdb")
    if found:
        return Path(found).parent
    for d in sorted(Path("/usr/lib/postgresql").glob("*/bin"), reverse=True):
        if (d / "initdb").exists():
            return d
    return None


@pytest.fixture(autouse=True)
def no_real_postgres(monkeypatch):
    """A DSN without its own host (`postgresql:///agent_team`) reaches no real server from a test.
    The throwaway cluster's DSNs name their host and port, so they are unaffected."""
    monkeypatch.setenv("PGHOST", "/nonexistent-agent-team-tests")
    monkeypatch.setenv("PGPORT", "1")


@pytest.fixture(autouse=True)
def no_apps_cmux(monkeypatch):
    """The suite runs inside cmux, which sets CMUX_BUNDLED_CLI_PATH for every surface: a test's
    own fake `cmux` must be the one that runs, so a test that wants the variable sets it."""
    monkeypatch.delenv("CMUX_BUNDLED_CLI_PATH", raising=False)


@pytest.fixture(autouse=True)
def no_real_github(monkeypatch):
    """`board take` asks GitHub about a seat's open PRs; in a test each one is clean unless the test
    says otherwise. Nor does a held seat message a real orchestrator."""
    sys.path.insert(0, str(SCRIPTS))
    import board

    monkeypatch.setattr(board, "pr_needs", lambda t, cwd: None)
    monkeypatch.setattr(board, "tell_orchestrator", lambda run, seat, text: None)


@pytest.fixture(autouse=True)
def no_headless_claude(monkeypatch):
    """A suite run by `claude -p` inherits its entrypoint, which hooks/calls.py reads: a test that wants it sets it."""
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)


@pytest.fixture
def own_sleep(monkeypatch):
    """Replace the sleep of one script, not of every module: `subprocess` sleeps on the same `time`
    while a command it gave a timeout is slow to end, so on a busy machine a test that counts sleeps
    or raises at the first one met that wait instead."""

    def replace(script, sleep):
        monkeypatch.setattr(script, "time", SimpleNamespace(**{**vars(time), "sleep": sleep}))

    return replace


@pytest.fixture(scope="session")
def pg_cluster():
    bindir = pg_bin()
    if bindir is None:
        pytest.skip("no Postgres server binaries (initdb) on this machine")
    root = Path(tempfile.mkdtemp(prefix="atpg"))
    data, sock = root / "data", root / "s"
    sock.mkdir()
    port = "5499"
    subprocess.run(
        [str(bindir / "initdb"), "-D", str(data), "-A", "trust", "-U", "test", "--no-sync"],
        check=True, capture_output=True,
    )
    opts = f"-k {sock} -p {port} -c listen_addresses='' -c fsync=off"
    subprocess.run(
        [str(bindir / "pg_ctl"), "-D", str(data), "-o", opts, "-l", str(root / "log"), "-w", "start"],
        check=True, capture_output=True,
    )
    try:
        yield f"postgresql:///postgres?host={sock}&port={port}&user=test"
    finally:
        subprocess.run([str(bindir / "pg_ctl"), "-D", str(data), "-m", "immediate", "stop"],
                       capture_output=True)
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def pg_dsn(pg_cluster):
    """A fresh database in the throwaway cluster, with the plugin's schema applied."""
    import sys

    sys.path.insert(0, str(SCRIPTS))
    import pg

    name = "t" + uuid.uuid4().hex[:12]
    pg.psql(pg_cluster, f"create database {name};", {})
    dsn = pg_cluster.replace("/postgres?", f"/{name}?")
    pg.migrate(dsn)
    return dsn


@pytest.fixture(scope="session")
def pg_psql(pg_cluster) -> str:
    """The throwaway cluster's psql by its full path, for a test that narrows PATH (pass it to pg.py
    as $AGENT_TEAM_PSQL). Session scope: it is found before any test's PATH changes."""
    return shlex.quote(str(pg_bin() / "psql"))


@pytest.fixture(autouse=True)
def no_real_saved_runs(monkeypatch, tmp_path_factory):
    """A run's launch makes its team's folder of saved runs, and its end saves there: never in the
    real ~/.local/share/agent-team-runs. A test that wants its own root sets AGENT_TEAM_SAVED."""
    monkeypatch.setenv("AGENT_TEAM_SAVED", str(tmp_path_factory.mktemp("saved")))


@pytest.fixture(autouse=True)
def no_named_person(monkeypatch):
    """The person is `user` in every test unless the test names them (human.py)."""
    monkeypatch.delenv("AGENT_TEAM_HUMAN", raising=False)


@pytest.fixture(autouse=True)
def no_cli_api_proxy(monkeypatch, tmp_path):
    """Seats start as their roster says unless the test sets your proxy: your shell's own setting
    (AGENT_TEAM_PROXY_ENV), or the checkout's .env, would put bin/proxied before every seat command."""
    monkeypatch.setenv("AGENT_TEAM_PROXY_ENV", str(tmp_path / "no-proxy.env"))
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import proxy  # the checkout's .env holds settings other than the proxy's, read past the file above

    monkeypatch.setattr(proxy, "OURS", tmp_path / "no-checkout.env")
    for name in ("AGENT_TEAM_SAVED_DB", "AGENT_TEAM_PUBLISH"):  # a saved run is announced only where a test says
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("TEAM_OWNER_HOME", raising=False)  # set in an agy seat (bin/lean)
