from __future__ import annotations

from datetime import datetime
from typing import Any, Optional, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

class ProjectCreate(BaseModel):
    name : str

class ProjectRead(BaseModel):
    id: int
    name: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True) #

class ExperimentCreate(BaseModel):
    name: str

class ExperimentRead(BaseModel):
    id: int
    project_id: int
    name: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class SpanIn(BaseModel):
    id: str
    parent_span_id: Optional[str] = None
    name: str
    kind: str = "function"
    status: str = "ok"
    input: Any = None
    output: Any = None
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    error_stacktrace: Optional[str] = None
    start_time: datetime
    end_time: Optional[datetime] = None
    duration_ms: Optional[float] = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class TraceIn(BaseModel):
    id: str
    project_id: int
    experiment_id: Optional[int] = None
    name: str
    status: str = "ok"
    input: Any = None
    output: Any = None
    start_time: datetime
    end_time: Optional[datetime] = None
    duration_ms: Optional[float] = None
    spans: list[SpanIn] = Field(min_length=1)

class TraceRead(BaseModel):
    """Short row for GET /v1/traces (no spans)."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: int
    experiment_id: Optional[int] = None
    name: str
    status: str
    start_time: datetime
    end_time: Optional[datetime] = None
    duration_ms: Optional[float] = None


class SpanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    parent_span_id: Optional[str] = None
    name: str
    kind: str
    status: str
    input: Any = None
    output: Any = None
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    error_stacktrace: Optional[str] = None
    start_time: datetime
    end_time: Optional[datetime] = None
    duration_ms: Optional[float] = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class SpanNode(SpanRead):
    orphaned: bool = False
    children: list[SpanNode] = Field(default_factory=list)


class TraceDetail(TraceRead):
    """Single-trace payload: metadata plus a nested span tree."""
    input: Any = None
    output: Any = None
    tree: list[SpanNode] = Field(default_factory=list)

class IngestRequest(BaseModel):
    traces: list[TraceIn] = Field(min_length=1)


class IngestResponse(BaseModel):
    traces: int
    spans: int

class RecordCreate(BaseModel):
    id: str = Field( min_length=1, max_length=200)
    inputs: dict[str, Any]
    expectations: Optional[dict[str, Any]] = None
    tags: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

class RecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: str
    dataset_id: int
    inputs: dict[str, Any]
    expectations: Optional[dict[str, Any]]
    tags: list[str]
    metadata: dict[str, Any] = Field(validation_alias=AliasChoices("meta", "metadata"))

class DataSetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    version: str = Field( min_length=1, max_length=16)
    records: list[RecordCreate]

class DataSetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    version: str
    created_at: datetime
    records: list[RecordRead]

class RunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_id: str
    project_id : int
    experiment_id: Optional[int] = None
    name: str 
    dataset_name : str
    dataset_version : str 
    config: dict[str, Any]
    status: str
    started_at: datetime
    ended_at: Optional[datetime]
    summary: Optional[dict[str, Any]]
    n_cases: int
    n_errors: int

class RunCreate(BaseModel):

    run_id : str = Field(min_length=1, max_length=32)
    project_id : int
    experiment_id: Optional[int] = None
    name: str 
    dataset_name : str
    dataset_version : str
    started_at: Optional[datetime] = None
    config: dict[str, Any] = Field(default_factory=dict)

class RunCaseIn(BaseModel):
    case_id: str = Field(min_length=1, max_length=200)
    output: Any = None
    scores: list[dict[str, Any]] = Field(default_factory=list)
    error: Optional[str] = None
    trace_id: Optional[str] = Field(default=None, max_length=32)
    latency_ms: Optional[float] = None

class RunCaseRead(RunCaseIn):
    model_config = ConfigDict(from_attributes=True)

class RunDetail(RunRead):
    cases: list[RunCaseRead]

class RunResultsIn(BaseModel):
    cases: list[RunCaseIn] = Field(max_length=500)

class RunFinish(BaseModel):
    status: Literal["completed", "failed"]
    ended_at: Optional[datetime] = None
    summary: Optional[dict[str, Any]] = None