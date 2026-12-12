from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query,status
from sqlalchemy.orm import Session

from app import models, schemas
from app.db import get_db
from .traces import get_trace

router = APIRouter(prefix="/v1/runs", tags=["Runs"])

@router.get("", response_model=List[schemas.RunRead])
def list_runs(project_id: Optional[str] = None,
    experiment_id: Optional[str] = None,
    dataset: Optional[str] = None,
    status: Optional[str] = Query(default=None, alias="status", pattern="^(running|completed|failed)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)):

    query = db.query(models.Runs)

    if project_id is not None:
        query = query.filter(models.Runs.project_id == project_id)
    if experiment_id is not None:
        query = query.filter(models.Runs.experiment_id == experiment_id)
    if dataset is not None:
        query = query.filter(models.Runs.dataset_name == dataset)
    if status is not None:
        query = query.filter(models.Runs.status == status)

    return query.order_by(models.Runs.started_at.desc()).limit(limit).offset(offset).all()


@router.get("/{run_id}", response_model=schemas.RunDetail)
def get_run_id(run_id: str, db: Session = Depends(get_db)):
    run_query = db.query(models.Runs).filter(models.Runs.run_id == run_id).first()
    if not run_query:
        raise HTTPException(status_code=404, detail="Run not found")
    return run_query


@router.get("/{run_id}/cases/{case_id}/trace")
def get_case_trace(run_id: str, case_id: str, db: Session = Depends(get_db)):
    case = db.get(models.RunCase, (run_id, case_id))
    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Case not found",
        )
    if case.trace_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Case has no trace",
    )
    trace = db.get(models.Trace, case.trace_id)
    if trace is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Trace not stored on the server (is tracing configured?)",
        )
    return get_trace(case.trace_id, db)

@router.post("", response_model=schemas.RunRead, status_code=201)
def create_run(body:schemas.RunCreate,db: Session = Depends(get_db)):
    run = models.Runs(
        run_id=body.run_id,
        project_id=body.project_id,
        experiment_id=body.experiment_id,
        name=body.name,
        dataset_name=body.dataset_name,
        status="running",
        started_at=body.started_at or datetime.now(timezone.utc),
        config=body.config,
        dataset_version=body.dataset_version,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run

@router.post("/{run_id}/results")
def upload_results(run_id: str, body: schemas.RunResultsIn, db: Session = Depends(get_db)):
    
    run = db.query(models.Runs).filter(models.Runs.run_id == run_id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    
    existing = {
        c.case_id: c
        for c in db.query(models.RunCase).filter(models.RunCase.run_id == run_id)
    }

    for item in body.cases:
        row = existing.get(item.case_id)
        if row is None:
            row = models.RunCase(run_id=run_id, case_id=item.case_id)
            db.add(row)
        row.output = item.output
        row.scores = item.scores
        row.error = item.error
        row.trace_id = item.trace_id
        row.latency_ms = item.latency_ms

    db.commit()
    return {"saved": len(body.cases)}


@router.patch("/{run_id}", response_model=schemas.RunRead)
def finish_run(run_id: str, body: schemas.RunFinish, db: Session = Depends(get_db)):
    run = db.query(models.Runs).filter(models.Runs.run_id == run_id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    if run.status != "running":
        raise HTTPException(status_code=409, detail="Run is already finished")

    cases = db.query(models.RunCase).filter(models.RunCase.run_id == run_id).all()
    
    run.n_cases = len(cases)
    run.n_errors = sum(1 for c in cases if c.error or any(s.get("error") for s in (c.scores or [])))
    run.status = body.status
    run.ended_at = body.ended_at or datetime.now(timezone.utc)
    run.summary = body.summary
    db.commit()
    db.refresh(run)
    return run