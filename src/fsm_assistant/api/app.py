"""FastAPI app over the core package. Thin: validate input, call the core, map errors to HTTP.

Run: ``make api`` (uvicorn, reload) or ``uv run uvicorn fsm_assistant.api.app:app``.
Endpoints are sync ``def`` so FastAPI runs them in its threadpool (SQLite and the Anthropic
client are blocking).
"""

from __future__ import annotations

import logging
import math
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..config import Settings
from ..context import Context
from ..db import DatabaseMissing, QueryError, QueryTimeout, execute
from ..events import EventLog
from ..guard import GuardError, check_sql
from ..llm import MODELS, LLMError, NoRecording, recorded_models
from ..nl2sql import ContextTurn, ask, recorded_questions
from ..rules import RuleError, evaluate_rule, propose_rule, warm_window_totals
from ..schema import schema_as_dict
from ..spend import all_time
from . import models as m
from .evals import evals_router, results_dir

log = logging.getLogger(__name__)

Session = Annotated[str | None, Header(alias="X-FSM-Session")]

# Built frontend (`make web-build`); served at `/` when it exists.
FRONTEND_DIST = Path(__file__).resolve().parents[3] / "frontend" / "dist"


def _error(status: int, error: str, reason: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": error, "reason": reason})


def _error_response(status: int, error: str, reason: str) -> JSONResponse:
    """The same body as ``_error``, for exception handlers."""
    return JSONResponse(status_code=status, content={"detail": {"error": error, "reason": reason}})


def create_app(
    settings: Settings | None = None,
    context: Context | None = None,
    frontend_dist: Path | None = None,
) -> FastAPI:
    settings = settings or (context.settings if context else Settings.from_env())
    ctx = context or Context.from_settings(settings)
    dist = frontend_dist if frontend_dist is not None else FRONTEND_DIST

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # The first rule evaluation would otherwise pay ~1.4 s for the window totals. A missing
        # or unreadable database must not stop the API: /api/health reports it as degraded.
        try:
            await run_in_threadpool(warm_window_totals, ctx)
        except Exception as e:
            log.warning("window totals not warmed: %s", e)
        yield

    app = FastAPI(title="FSM Assistant API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
    app.state.ctx = ctx
    replaying = ctx.settings.llm_mode == "replay"
    events = EventLog(settings.events_path)

    @app.exception_handler(DatabaseMissing)
    def database_missing(_: Request, e: DatabaseMissing) -> JSONResponse:
        # Any route that needs the database (schema, ask, query, rules) ends here when it is
        # missing; the reason leaves out the path (logged instead).
        log.error("%s", e)
        reason = "The database is not available. Run `make setup` to build it."
        return _error_response(503, "database_unavailable", reason)

    @app.exception_handler(LLMError)
    def llm_failure(_: Request, e: LLMError) -> JSONResponse:
        # The model could not be reached at all (model-level outcomes are 200s with a status).
        if isinstance(e, NoRecording):
            return _error_response(404, "no_recording", str(e))
        return _error_response(503, "llm_unavailable", str(e))

    def pick_model(requested: str | None) -> str:
        model = requested or settings.model
        if requested and (requested not in MODELS or not MODELS[requested].selectable):
            choices = ", ".join(k for k, v in MODELS.items() if v.selectable)
            raise _error(
                400, "unknown_model", f"Unknown model {requested!r}. Available: {choices}."
            )
        return model

    @app.get("/api/health", response_model=m.HealthOut)
    def health() -> dict[str, Any]:
        db_ok, db_error = True, None
        try:
            with closing(ctx.connect()) as conn:
                conn.execute("SELECT 1 FROM transactions LIMIT 1").fetchall()
        except Exception as e:  # no local paths over HTTP (the 503 handler hides them too)
            db_ok = False
            db_error = (
                "Database not found: run `make setup`."
                if isinstance(e, DatabaseMissing)
                else f"Database error: {type(e).__name__}."
            )
        return {
            "status": "ok" if db_ok else "degraded",
            "db_path": settings.db_path.name,
            "db_ok": db_ok,
            "db_error": db_error,
            "llm_mode": settings.llm_mode,
            "model": settings.model,
        }

    @app.get("/api/schema")
    def schema() -> dict[str, Any]:
        return schema_as_dict(ctx.schema)

    # The picker offers every selectable model; in replay mode only those with recordings (read
    # once at startup), unless none of them has any.
    offered = [info for info in MODELS.values() if info.selectable]
    if settings.llm_mode == "replay":
        recorded = recorded_models(*settings.replay_dirs)
        offered = [info for info in offered if info.id in recorded] or offered

    @app.get("/api/models", response_model=m.ModelsOut)
    def list_models() -> dict[str, Any]:
        return {
            "default": settings.model,
            "models": [
                {
                    "id": info.id,
                    "label": info.label,
                    "input_per_mtok": info.input_per_mtok,
                    "output_per_mtok": info.output_per_mtok,
                    "default": info.id == settings.model,
                }
                for info in offered
            ],
        }

    @app.get("/api/replay/questions", response_model=m.ReplayQuestionsOut)
    def replay_questions() -> dict[str, Any]:
        """Questions that have a recorded answer (replay mode only; empty otherwise)."""
        if settings.llm_mode != "replay":
            return {"questions": []}
        return {"questions": recorded_questions(*settings.replay_dirs)}

    @app.get("/api/spend", response_model=m.SpendOut)
    def spend() -> dict[str, Any]:
        """All-time model spend on this machine: live answers and rules, plus live eval runs."""
        s = all_time(settings.events_path, results_dir())
        return {**asdict(s), "total_usd": s.total_usd}

    @app.post("/api/ask", response_model=m.AskOut)
    def ask_endpoint(body: m.AskIn, session: Session = None) -> dict[str, Any]:
        model = pick_model(body.model)
        try:
            res = ask(
                ctx,
                body.question,
                model=model,
                history=[ContextTurn(question=h.question, sql=h.sql) for h in body.history],
                summarize=body.summarize,
            )
        except (LLMError, DatabaseMissing):  # becomes a 404/503: still one answer, status "error"
            events.log(
                "answer_returned",
                session,
                question=body.question,
                status="error",
                model=model,
                replayed=replaying,  # an unrecorded replay question is a demo, not real use
            )
            raise
        # The question and SQL are logged as typed (no result rows).
        events.log(
            "answer_returned",
            session,
            question=res.question,
            sql=res.sql,
            status=res.status,
            repairs=max(0, len(res.attempts) - 1),
            latency_ms=res.latency_ms,
            cost_usd=res.usage.cost_usd,
            model=res.model,
            row_count=res.row_count,
            replayed=res.replayed,
        )
        return asdict(res)

    @app.post("/api/query", response_model=m.QueryOut)
    def query_endpoint(body: m.QueryIn, session: Session = None) -> dict[str, Any]:
        """Run SQL the FSM edited by hand — through the same guard and read-only executor."""

        def edited(ok: bool, sql: str | None = None, row_count: int | None = None) -> None:
            if body.from_sql:  # an edit of an answer's SQL (the "Run edited SQL" button)
                events.log(
                    "sql_edited",
                    session,
                    from_sql=body.from_sql,
                    sql=sql,
                    row_count=row_count,
                    ok=ok,
                )

        try:
            guarded = check_sql(body.sql, ctx.schema, max_rows=settings.max_rows)
        except GuardError as e:
            edited(False)
            raise _error(400, "guard_rejected", e.reason) from e
        try:
            with closing(ctx.connect()) as conn:
                qr = execute(
                    conn,
                    guarded.run_sql,
                    max_rows=settings.max_rows,
                    timeout_s=settings.query_timeout_s,
                )
        except QueryTimeout as e:
            edited(False, guarded.sql)
            raise _error(408, "timeout", str(e)) from e
        except QueryError as e:
            edited(False, guarded.sql)
            raise _error(400, "sqlite_error", str(e)) from e
        edited(True, guarded.sql, qr.row_count)
        return {
            "sql": guarded.sql,
            "columns": qr.columns,
            "rows": qr.rows,
            "row_count": qr.row_count,
            "truncated": qr.truncated,
            "limit_added": guarded.limit_added,
            "query_ms": qr.elapsed_ms,
        }

    @app.post("/api/rules/evaluate", response_model=m.RuleEvaluationOut)
    def evaluate_endpoint(body: m.RuleIn, session: Session = None) -> dict[str, Any]:
        try:
            ev = evaluate_rule(ctx, body.where_clause)
        except RuleError as e:
            raise _error(400, "invalid_rule", e.reason) from e
        events.log(
            "rule_evaluated",
            session,
            where_clause=ev.where_clause,
            query_ms=ev.query_ms,
            **_holdout(ev),
        )
        return asdict(ev)

    @app.post("/api/rules/propose", response_model=m.ProposeOut)
    def propose_endpoint(body: m.ProposeIn, session: Session = None) -> dict[str, Any]:
        model = pick_model(body.model)
        try:
            res = propose_rule(ctx, body.insight, model=model, context_sql=body.context_sql)
        except (LLMError, DatabaseMissing):  # becomes a 404/503: logged as a failed proposal
            events.log(
                "rule_proposed",
                session,
                insight=body.insight,
                status="error",
                model=model,
                replayed=replaying,
            )
            raise
        events.log(
            "rule_proposed",
            session,
            insight=res.insight,
            status=res.status,
            where_clause=res.where_clause,
            repairs=max(0, len(res.attempts) - 1),
            latency_ms=res.latency_ms,
            cost_usd=res.usage.cost_usd,
            model=res.model,
            replayed=res.replayed,
            **_holdout(res.evaluation),
        )
        return asdict(res)

    @app.post("/api/events", status_code=204)
    def client_event(body: m.EventIn, session: Session = None) -> None:
        """Events only the browser knows about (a rule saved to its localStorage rule book)."""
        fields = body.model_dump(exclude={"type"})
        if any(isinstance(v, float) and not math.isfinite(v) for v in fields.values()):
            raise _error(422, "invalid_event", "Numbers must be finite.")
        events.log(body.type, session, **fields)

    app.include_router(evals_router())  # before the SPA catch-all

    if (dist / "index.html").is_file():
        _serve_frontend(app, dist)

    return app


def _holdout(ev: Any) -> dict[str, Any]:
    """Holdout precision / recall / alerts of a rule evaluation, for the event log."""
    w = next((w for w in ev.windows if w.name == "holdout"), None) if ev else None
    return {"precision": w.precision, "recall": w.recall, "alerts": w.alerts} if w else {}


def _serve_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built SPA at ``/``; unknown non-API paths get ``index.html`` (client routes)."""
    index = dist / "index.html"
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    # Registered last, so every /api route above wins. Unknown /api/* paths stay JSON 404s.
    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        target = (dist / path).resolve()
        if path and target.is_file() and dist.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(index)


def __getattr__(name: str) -> Any:
    # `uvicorn fsm_assistant.api.app:app` builds the app from the environment on first access,
    # so importing this module (e.g. in tests) never needs a database or an API key.
    if name == "app":
        return create_app()
    raise AttributeError(name)
