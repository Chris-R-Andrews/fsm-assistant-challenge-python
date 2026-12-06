"""Pydantic request/response models: the HTTP contract the React app is built against."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Status = Literal["ok", "explained", "needs_clarification", "unanswerable", "failed", "refused"]


class UsageOut(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    cost_usd: float = 0.0
    calls: int = 0


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    db_path: str
    db_ok: bool
    db_error: str | None = None
    llm_mode: str
    model: str


class ModelOut(BaseModel):
    id: str
    label: str
    input_per_mtok: float
    output_per_mtok: float
    default: bool


class ModelsOut(BaseModel):
    default: str
    models: list[ModelOut]


# Free text: surrounding whitespace removed, then required non-empty (a blank question is a 422).
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Insight = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ContextTurnIn(BaseModel):
    question: str = Field(max_length=2000)  # history goes to the model: same caps as new input
    sql: str | None = Field(default=None, max_length=20000)


class AskIn(BaseModel):
    question: Question
    model: str | None = None
    history: list[ContextTurnIn] = Field(default_factory=list, max_length=20)
    summarize: bool = True


class AttemptOut(BaseModel):
    sql: str
    error: str | None = None
    stage: str | None = None


class GroundingOut(BaseModel):
    checked: bool = False
    figures: int = 0
    ungrounded: list[str] = []


class AskOut(BaseModel):
    status: Status
    question: str
    model: str
    sql: str | None = None
    explanation: str = ""
    assumptions: list[str] = []
    clarifying_question: str | None = None
    missing: str | None = None
    columns: list[str] = []
    rows: list[list[Any]] = []
    row_count: int = 0
    truncated: bool = False
    limit_added: bool = False
    query_ms: float | None = None
    summary: str | None = None
    grounding: GroundingOut = GroundingOut()
    attempts: list[AttemptOut] = []
    error: str | None = None
    refusal_category: str | None = None
    usage: UsageOut = UsageOut()
    latency_ms: float = 0.0
    replayed: bool = False
    hand_authored: bool = False  # replayed from hand-authored fixtures (placeholder usage)
    base_rate: float | None = None
    discovery_base_rate: float | None = None
    holdout_base_rate: float | None = None


class QueryIn(BaseModel):
    sql: str = Field(min_length=1, max_length=20000)
    # The SQL of the answer being edited, so the edit rate can be computed (logged, not run).
    from_sql: str | None = Field(default=None, max_length=20000)


class QueryOut(BaseModel):
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool
    limit_added: bool
    query_ms: float


class RuleIn(BaseModel):
    where_clause: str = Field(min_length=1, max_length=5000)


class WindowScoreOut(BaseModel):
    name: str
    start: str
    end_exclusive: str
    transactions: int
    labelled: int
    fraud: int
    alerts: int
    labelled_alerts: int
    unlabelled_alerts: int
    fraud_caught: int
    precision: float | None
    recall: float | None
    base_rate: float | None
    lift: float | None
    alert_rate: float | None
    alerts_per_day: float


class VerdictOut(BaseModel):
    holds: bool
    label: Literal["Holds up", "Does not hold up"]
    reasons: list[str] = []


class RuleEvaluationOut(BaseModel):
    where_clause: str
    windows: list[WindowScoreOut]
    sample_columns: list[str] = []
    sample_rows: list[list[Any]] = []
    query_ms: float = 0.0
    warnings: list[str] = []
    verdict: VerdictOut | None = None


class ProposeIn(BaseModel):
    insight: Insight
    model: str | None = None
    context_sql: str | None = Field(default=None, max_length=20000)


class ProposeOut(BaseModel):
    status: Status
    insight: str
    model: str
    where_clause: str | None = None
    rationale: str = ""
    assumptions: list[str] = []
    clarifying_question: str | None = None
    evaluation: RuleEvaluationOut | None = None
    attempts: list[dict[str, Any]] = []
    error: str | None = None
    refusal_category: str | None = None
    usage: UsageOut = UsageOut()
    latency_ms: float = 0.0
    replayed: bool = False
    hand_authored: bool = False  # replayed from hand-authored fixtures (placeholder usage)


class EventIn(BaseModel):
    """A browser-reported event (strict: unknown fields are a 422, so nothing else gets logged)."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["rule_saved"]
    where_clause: str = Field(min_length=1, max_length=5000)
    status: Literal["Draft", "Candidate", "Rejected"]
    precision: float | None = None
    recall: float | None = None
    alerts: int | None = None


class ReplayQuestionsOut(BaseModel):
    questions: list[str] = []


class SpendOut(BaseModel):
    total_usd: float
    app_usd: float
    app_calls: int
    evals_usd: float
    eval_runs: int
    since: str | None = None


class ErrorOut(BaseModel):
    """Body of every 4xx/5xx from this API: ``{"detail": {"error": ..., "reason": ...}}``."""

    error: str
    reason: str
