"""Checks that bad input to the scenario runner's path/name endpoints is rejected and leaves the runner healthy.

/run_locust used to import Locust in-process, which gevent-patches the whole runner and starves the
thread-based db-matrix scenarios until the pod restarts (see scenario_service/README.md, Design notes).
The first group is safe for the daily suite. The live test at the bottom starts real db-matrix runs, so it
is opted in with RUN_DBMATRIX_LIVE_TESTS=1 like the other db-matrix live tests.
"""

import os
import time

import pytest
import requests

SCENARIO_SERVICE_URL = os.getenv("SCENARIO_SERVICE_URL", "http://localhost:8000")
API = f"{SCENARIO_SERVICE_URL}/scenario-runner/api"

# Color-directed like the other post-deploy tests: validate the just-deployed color before cutover.
TARGET_COLOR = os.getenv("TARGET_COLOR", "").strip()
HEADERS = {"X-Test-Env": TARGET_COLOR} if TARGET_COLOR else {}

RUN_DBMATRIX_LIVE_TESTS = os.getenv("RUN_DBMATRIX_LIVE_TESTS", "").lower() in ("1", "true")
_live = pytest.mark.skipif(
    not RUN_DBMATRIX_LIVE_TESTS,
    reason="starts live db-matrix scenarios; only run in a dedicated sandbox verification pass "
    "(set RUN_DBMATRIX_LIVE_TESTS=1)",
)

# Names seen hitting the runner (missing file, traversal in several encodings, bare names with no .py).
BAD_LOCUSTFILE_NAMES = [
    "nope_xyz.py",
    "nonexistent_file.py",
    "..",
    ".",
    "%2e%2e",
    "..%2F..%2Fproc%2Fself%2Fenviron",
    "%2Fetc%2Fpasswd",
    "..%5C..%5C..%5Cetc%5Cpasswd",
    "%252e%252e%252f%252e%252e%252fproc%252fself%252fenviron",
    "..%252F..%252Fproc%252Fself%252Fenviron",
    "..%c0%af..%c0%afproc%c0%afself%c0%afenviron",
    "..%EF%BC%8F..%EF%BC%8Fproc%EF%BC%8Fself%EF%BC%8Fenviron",
    "locustfiles.py%3F%3D1",
    "test",
    "basic",
    "relibank",
    "pay_cancel",
]


def _post(path: str, **kwargs) -> requests.Response:
    return requests.post(f"{API}/{path}", headers=HEADERS, timeout=kwargs.pop("timeout", 30), **kwargs)


@pytest.mark.parametrize("name", BAD_LOCUSTFILE_NAMES)
def test_run_locust_rejects_bad_names(name):
    resp = _post(f"run_locust/{name}")
    assert resp.status_code in (404, 422), f"{name}: {resp.status_code} {resp.text}"


@pytest.mark.parametrize("num_users", ["notint", "0", "-1", "101"])
def test_run_locust_rejects_bad_num_users(num_users):
    """Rejected before any Locust process starts, even for a file that exists."""
    resp = _post("run_locust/pay_cancel.py", params={"num_users": num_users})
    assert resp.status_code == 422, f"num_users={num_users}: {resp.status_code} {resp.text}"


@pytest.mark.parametrize(
    "path",
    [
        "run_script/..%252F..%252Fetc%252Fpasswd/status",
        "run_script/%2Fproc%2Fself%2Fenviron/status",
        "run_script/noisy-neighbor/status",
        "run_script",
    ],
)
def test_run_script_paths_are_not_routes(path):
    resp = requests.get(f"{API}/{path}", headers=HEADERS, timeout=10)
    assert 400 <= resp.status_code < 500, f"{path}: {resp.status_code} {resp.text}"


@pytest.mark.parametrize("path", ["trigger_chaos/unknown", "trigger_stress/unknown", "trigger_chaos/..%252Fetc"])
def test_unknown_chaos_and_stress_names_do_not_error(path):
    resp = _post(path)
    assert resp.status_code < 500, f"{path}: {resp.status_code} {resp.text}"


# These two have dedicated routes that ignore dry_run and flip a real flag, so never dry-run them.
_NO_DRY_RUN = {"dem-memory-leak-45min", "dem-memory-leak-10min"}


def test_chaos_and_stress_dry_runs_work_after_bad_run_locust_calls():
    """A patched runner answered chaos/stress calls with 500s; a dry run exercises the same Kubernetes client path."""
    for name in BAD_LOCUSTFILE_NAMES:
        _post(f"run_locust/{name}")
    scenarios = requests.get(f"{API}/scenarios", headers=HEADERS, timeout=10).json()
    for kind, endpoint in (("chaos-mesh", "trigger_chaos"), ("stress-chaos", "trigger_stress")):
        name = next(s["name"] for s in scenarios if s["type"] == kind and s["name"] not in _NO_DRY_RUN)
        resp = _post(f"{endpoint}/{name}", params={"dry_run": "true"}, timeout=10)
        assert resp.status_code == 200, f"{endpoint}/{name}: {resp.status_code} {resp.text}"
        assert resp.json().get("dry_run") is True, resp.text


def _wait_until_idle(scenario: str, timeout: int) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snap = requests.get(f"{API}/db-matrix/{scenario}/status", headers=HEADERS, timeout=10).json()
        if not snap["running"]:
            return snap
        time.sleep(3)
    raise TimeoutError(f"{scenario} did not finish within {timeout}s")


@_live
def test_db_matrix_scenarios_complete_after_bad_run_locust_calls():
    """Plan Regression and Competing Query make progress and finish after the bad calls above."""
    for name in BAD_LOCUSTFILE_NAMES:
        _post(f"run_locust/{name}")

    started = time.monotonic()
    resp = _post("db-matrix/competing-query/start", params={"duration": 20}, timeout=60)
    assert resp.status_code == 200, resp.text
    assert time.monotonic() - started < 20, "competing-query /start was slow"
    try:
        time.sleep(12)
        snap = requests.get(f"{API}/db-matrix/competing-query/status", headers=HEADERS, timeout=10).json()
        assert snap["stats"]["iterations"] >= 1, snap
    finally:
        _post("db-matrix/competing-query/stop")
    _wait_until_idle("competing-query", timeout=60)

    started = time.monotonic()
    resp = _post("db-matrix/plan-regression/start", params={"duration": 30}, timeout=60)
    assert resp.status_code == 200, resp.text
    assert time.monotonic() - started < 20, "plan-regression /start was slow"
    snap = _wait_until_idle("plan-regression", timeout=120)
    assert snap["stats"]["baseline_iterations"] >= 1, snap
    assert snap["stats"]["index_dropped"] is True, snap
    assert snap["index_present"] is True, snap
    assert snap["index_restore_error"] is None, snap
