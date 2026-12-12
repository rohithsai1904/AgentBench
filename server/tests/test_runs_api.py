import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
pytest.importorskip("httpx")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.dialects.postgresql import JSONB  # noqa: E402
from sqlalchemy.ext.compiler import compiles  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db import Base, get_db  # noqa: E402
from server.routers import dataset, ingest, projects, runs, traces  # noqa: E402


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(element, compiler, **kw):
    return "JSON"


def make_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(engine)

    app = FastAPI()
    app.include_router(projects.router)
    app.include_router(ingest.router)
    app.include_router(traces.router)
    app.include_router(dataset.router)
    app.include_router(runs.router)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


@pytest.fixture
def tc():
    return make_client()


RUN_ID = "a" * 32


def new_run(tc, run_id=RUN_ID):
    project = tc.post("/v1/projects", json={"name": "demo"}).json()
    
    return tc.post("/v1/runs", json={
        "run_id": run_id,
        "project_id": project["id"],
        "dataset_name": "support",
        "dataset_version": "v1",
        "name": "prompt v1",
        "config": {"temperature": 0},
    })


def test_create_run(tc):
    r = new_run(tc)
    assert r.status_code == 201
    body = r.json()
    assert body["run_id"] == RUN_ID
    assert body["status"] == "running"
    assert body["n_cases"] == 0


def test_get_unknown_run_is_404(tc):
    assert tc.get("/v1/runs/nope").status_code == 404


def test_upload_twice_does_not_duplicate(tc):
    new_run(tc)
    case = {"case_id": "r0", "output": {"a": 1}, "scores": []}
    for _ in range(2):
        r = tc.post(f"/v1/runs/{RUN_ID}/results", json={"cases": [case]})
        assert r.status_code == 200
    detail = tc.get(f"/v1/runs/{RUN_ID}").json()
    assert [c["case_id"] for c in detail["cases"]] == ["r0"]


def test_finish_counts_cases_and_errors(tc):
    new_run(tc)
    cases = [
        {"case_id": "r0", "scores": [{"name": "x", "value": 1.0}]},
        {"case_id": "r1", "scores": [], "error": "boom"},
    ]
    tc.post(f"/v1/runs/{RUN_ID}/results", json={"cases": cases})
    r = tc.patch(f"/v1/runs/{RUN_ID}", json={"status": "completed"})
    assert r.status_code == 200
    assert r.json()["n_cases"] == 2
    assert r.json()["n_errors"] == 1
    assert r.json()["status"] == "completed"
    assert r.json()["ended_at"] is not None


def test_finishing_twice_is_409(tc):
    new_run(tc)
    assert tc.patch(f"/v1/runs/{RUN_ID}", json={"status": "completed"}).status_code == 200
    assert tc.patch(f"/v1/runs/{RUN_ID}", json={"status": "completed"}).status_code == 409


def test_too_many_cases_is_422(tc):
    new_run(tc)
    cases = [{"case_id": str(i)} for i in range(501)]
    assert tc.post(f"/v1/runs/{RUN_ID}/results", json={"cases": cases}).status_code == 422


def test_case_trace_without_trace_id_is_404(tc):
    new_run(tc)
    tc.post(f"/v1/runs/{RUN_ID}/results", json={"cases": [{"case_id": "r0"}]})
    assert tc.get(f"/v1/runs/{RUN_ID}/cases/r0/trace").status_code == 404
