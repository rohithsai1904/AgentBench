from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Optional, Sequence

from .evaluator.evaluator import Evaluator
from .results import CaseResult, RunResult
from .runner import run_dataset

log = logging.getLogger("agentbench")


def case_payload(case_result: CaseResult, position: int) -> dict:
    """One case in the shape of the server's RunCaseIn."""
    data = case_result.to_dict()
    data["position"] = position
    return data


async def run_tracked(
    client: Any,
    dataset: Iterable[Any],
    task: Callable[[dict], Any],
    evaluators: Sequence[Evaluator],
    *,
    project: str,
    experiment: Optional[str] = None,
    name: Optional[str] = None,
    config: Optional[dict] = None,
    summarize: Optional[Callable[[RunResult], dict]] = None,
    **run_options: Any,
) -> RunResult:
    """Like run_dataset, but the run is stored on the server. Saving is best effort:
    if the server is down, the run still finishes locally and you still get the RunResult.
    """
    evaluators = list(evaluators)
    cases = list(dataset)
    positions = {getattr(c, "id", None): i for i, c in enumerate(cases)}
    run_id = uuid.uuid4().hex
    dataset_name = getattr(dataset, "name", "unnamed")
    dataset_version = getattr(dataset, "version", "")

    # 1. Register the run. If this fails, carry on without saving anything.
    tracked = True
    try:
        project_id = client.get_or_create_project(project)["id"]
        experiment_id = client.get_or_create_experiment(project_id, experiment)["id"] if experiment else None
        client.create_run(
            project_id, run_id, dataset_name=dataset_name, dataset_version=dataset_version,
            config={"evaluators": [e.name for e in evaluators], **(config or {})},
            experiment_id=experiment_id, name=name, started_at=datetime.now(timezone.utc),
        )
    except Exception:
        tracked = False
        log.warning("agentbench: could not register the run on the server; running without saving", exc_info=True)

    # 2. Save every case as it finishes. After the FIRST failed upload, stop trying (the server
    #    is probably down, and every attempt would wait for a timeout); step 4 retries once.
    upload_failed = False

    def on_case_done(result: CaseResult) -> None:
        nonlocal upload_failed
        if not tracked or upload_failed:
            return
        try:
            client.upload_results(run_id, [case_payload(result, positions.get(result.case_id, 0))])
        except Exception:
            upload_failed = True
            log.warning("agentbench: upload failed; will retry once when the run ends", exc_info=True)

    # 3. Run. If the runner itself crashes, mark the run failed and re-raise.
    try:
        run = await run_dataset(
            dataset, task, evaluators, run_id=run_id, config=config, on_case_done=on_case_done, **run_options
        )
    except Exception:
        if tracked:
            try:
                client.finish_run(run_id, "failed")
            except Exception:
                log.warning("agentbench: could not mark the run as failed", exc_info=True)
        raise

    # 4. Finish. If any upload was lost, send everything once (the server upserts, so this is safe).
    if tracked:
        try:
            if upload_failed:
                client.upload_results(
                    run_id, [case_payload(c, positions.get(c.case_id, i)) for i, c in enumerate(run.cases)]
                )
            client.finish_run(
                run_id, "completed", summary=summarize(run) if summarize else None, ended_at=run.ended_at
            )
        except Exception:
            log.warning("agentbench: could not finish saving the run", exc_info=True)
    return run


def load_run(client: Any, run_id: str) -> RunResult:
    """Fetch a saved run from the server and rebuild it as a RunResult."""
    return RunResult.from_dict(client.get_run(run_id))