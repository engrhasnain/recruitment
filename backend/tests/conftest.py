import os
import tempfile

# Tests use their own copy of the data, so they never touch the demo someone is presenting.
os.environ["AGENCY_DATA_DIR"] = tempfile.mkdtemp(prefix="agency-tests-")
os.environ["AGENCY_LLM_MODE"] = "offline"

import pytest
from fastapi.testclient import TestClient

from app import seed
from app.core import regions
from app.db import Session, restore_snapshot
from app.main import app

REPORT = []


@pytest.fixture(scope="session", autouse=True)
def _data():
    seed.build(verbose=False)


@pytest.fixture(autouse=True)
def clean(_data):
    restore_snapshot()
    with Session() as s:
        regions.apply_saved(s)
    yield


@pytest.fixture
def db():
    with Session() as s:
        yield s


class Api:
    def __init__(self, client, email=None):
        self.c, self.h = client, {}
        if email:
            r = client.post("/api/login", json={"email": email, "password": "demo1234"})
            assert r.status_code == 200, r.text
            self.h = {"Authorization": f"Bearer {r.json()['token']}"}

    def get(self, url, code=200, **kw):
        r = self.c.get("/api" + url, headers=self.h, **kw)
        assert r.status_code == code, f"{url}: {r.status_code} {r.text[:300]}"
        return r.json() if "json" in r.headers.get("content-type", "") else r

    def post(self, url, body=None, code=200):
        r = self.c.post("/api" + url, json=body or {}, headers=self.h)
        assert r.status_code == code, f"{url}: {r.status_code} {r.text[:300]}"
        return r.json()

    def approve(self, *ids, **kw):
        return self.post("/approvals/decide", {"ids": list(ids), "decision": "approve", **kw})["results"]


@pytest.fixture
def http():
    return TestClient(app)


@pytest.fixture
def consultant(http):
    return Api(http, "daniel@tarnwick.example")


@pytest.fixture
def owner(http):
    return Api(http, "eleanor@tarnwick.example")


@pytest.fixture
def compliance(http):
    return Api(http, "ingrid@tarnwick.example")


@pytest.fixture
def finance(http):
    return Api(http, "omar@tarnwick.example")


@pytest.fixture
def public(http):
    return Api(http)


@pytest.fixture
def record():
    """Adds a line to the saved acceptance report."""
    def add(module, criterion, measured):
        REPORT.append((module, criterion, measured))
    return add


def pytest_sessionfinish(session, exitstatus):
    if not REPORT:
        return
    from datetime import datetime
    from pathlib import Path
    out = Path(__file__).resolve().parent.parent.parent / "docs" / "acceptance-report.md"
    out.parent.mkdir(exist_ok=True)
    rows = "\n".join(f"| {m} | {c} | {v} |" for m, c, v in sorted(REPORT))
    out.write_text(f"# Acceptance report\n\nRun on {datetime.now():%d %B %Y, %H:%M}, on synthetic data, using the offline drafting engine. "
                   f"Suite result: {'PASS' if exitstatus == 0 else 'FAIL'} ({session.testscollected} tests).\n\n| Module | Criterion from the spec | Measured |\n|---|---|---|\n{rows}\n", encoding="utf-8")
