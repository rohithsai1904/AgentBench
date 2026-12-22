"""End-to-end fake-agent evaluation, persistence, trace lookup, and comparison.

Run from the repository root with the AgentBench API available at http://localhost:8000:
    PYTHONPATH=sdk python sdk/examples/support_agent_evaluation_flow.py
Pass a different API URL as an optional argument.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
from dataclasses import dataclass

import agentbench
from agentbench import AgentBench, AgentBenchError, instrument_anthropic, observe, tool, trace
from agentbench.datasets import Dataset, Record, _generate_version
from agentbench.evaluation import Evaluator, Score, compare
from agentbench.evaluation.evaluator.ExactMatch import ExactMatch
from agentbench.evaluation.evaluator.FieldMatch import FieldMatch
from agentbench.evaluation.evaluator.LLMJudge import LLMJudge
from agentbench.evaluation.evaluator.Similarity import Similarity
from agentbench.evaluation.evaluator.TokenF1 import TokenF1
from agentbench.evaluation.evaluator.ToolArgsMatch import ToolArgsMatch
from agentbench.evaluation.evaluator.ToolCalled import ToolCalled
from agentbench.evaluation.evaluator.ToolNotCalled import ToolNotCalled
from agentbench.evaluation.judge.client import FakeJudge
from agentbench.evaluation.runner import summarize
from agentbench.evaluation.tracking import load_run, run_tracked
from agentbench.tracing import set_exporter


PROJECT_NAME = "support-agent-demo"
EXPERIMENT_NAME = "refund-policy-comparison"
DATASET_NAME = "support-refunds-demo"

ORDERS = {
    f"ORD-{index:04d}": {
        "id": f"ORD-{index:04d}",
        "item": item,
        "days_since_delivery": days,
        "total": round(12.5 + index * 17.25, 2),
    }
    for index, (item, days) in enumerate(
        [
            ("wireless headphones", 2),
            ("USB-C cable", 14),
            ("desk lamp", 29),
            ("mechanical keyboard", 30),
            ("webcam", 31),
            ("monitor stand", 45),
            ("noise-canceling earbuds", 60),
            ("portable charger", 90),
        ],
        start=1,
    )
}


@dataclass
class FakeUsage:
    input_tokens: int
    output_tokens: int


@dataclass
class FakeTextBlock:
    text: str


@dataclass
class FakeResponse:
    model: str
    content: list[FakeTextBlock]
    usage: FakeUsage


class FakeMessages:
    def create(self, *, model: str, max_tokens: int, system: str, messages: list[dict]) -> FakeResponse:
        user_message = messages[-1]["content"]
        payload = json.loads(user_message)
        order = payload["order"]
        policy_days = int(re.search(r"within (\d+) days", system).group(1))

        if order is None:
            text = "I couldn't find that order. Please check the order number. ACTION: none"
        elif order["days_since_delivery"] > policy_days:
            text = "That order is outside our refund window. ACTION: none"
        else:
            text = f"I've started a refund for your {order['item']}. ACTION: refund"

        return FakeResponse(
            model=model,
            content=[FakeTextBlock(text)],
            usage=FakeUsage(
                input_tokens=len((system + user_message).split()),
                output_tokens=len(text.split()),
            ),
        )


class FakeAnthropic:
    def __init__(self) -> None:
        self.messages = FakeMessages()


anthropic_client = instrument_anthropic(FakeAnthropic())


@observe(name="orders_database_lookup")
def query_order(order_id: str) -> dict | None:
    return ORDERS.get(order_id)


@tool
def lookup_order(order_id: str) -> dict | None:
    return query_order(order_id)


@tool
def issue_refund(order_id: str, amount: float) -> dict:
    return {"refund_id": f"REF-{order_id}", "amount": amount, "status": "issued"}


@trace(name="fake_support_agent")
def run_support_agent(customer_message: str, order_id: str, policy_days: int) -> dict:
    order = lookup_order(order_id)
    response = anthropic_client.messages.create(
        model="fake-claude-1",
        max_tokens=200,
        system=f"Refund eligible orders delivered within {policy_days} days.",
        messages=[
            {
                "role": "user",
                "content": json.dumps(
                    {"customer_message": customer_message, "order": order}
                ),
            }
        ],
    )
    model_reply = response.content[0].text
    reply, action = model_reply.rsplit(" ACTION: ", maxsplit=1)
    refund = None
    if action == "refund" and order is not None:
        refund = issue_refund(order["id"], order["total"])
    refund_issued = refund is not None

    return {
        "reply": reply,
        "refund": refund,
        "refund_issued": refund_issued,
        "action": "refund" if refund_issued else "none",
        "trace_id": agentbench.current_span().trace_id,
    }


def build_dataset() -> Dataset:
    records = []
    requests = (
        "The {item} arrived damaged. Can I get a refund?",
        "I'd like my money back for the {item}, please.",
    )
    order_ids = [*ORDERS, "ORD-MISSING-1", "ORD-MISSING-2"]
    for order_index, order_id in enumerate(order_ids, start=1):
        order = ORDERS.get(order_id)
        item = order["item"] if order else "item from this order"
        expected_refund = order is not None and order["days_since_delivery"] <= 60
        expected_phrase = (
            "refund" if expected_refund else "outside" if order else "couldn't find"
        )
        expected_reply = (
            f"I've started a refund for your {item}."
            if expected_refund
            else "That order is outside our refund window."
            if order
            else "I couldn't find that order. Please check the order number."
        )
        expected_args = {"lookup_order": {"order_id": order_id}}
        if expected_refund:
            expected_args["issue_refund"] = {
                "order_id": order_id,
                "amount": order["total"],
            }
        for request_index, template in enumerate(requests, start=1):
            records.append(
                Record(
                    id=f"refund-{order_index:02d}-{request_index}",
                    inputs={
                        "customer_message": template.format(item=item),
                        "order_id": order_id,
                    },
                    expectations={
                        "refund": expected_refund,
                        "reply_contains": expected_phrase,
                        "answer": expected_reply,
                        "fields": {
                            "refund_issued": expected_refund,
                            "action": "refund" if expected_refund else "none",
                        },
                        "expected_tools": ["lookup_order"],
                        "expected_args": expected_args,
                    },
                    tags=("missing-order",) if order is None else (
                        "eligible" if expected_refund else "expired",
                    ),
                    metadata={
                        "days_since_delivery": order["days_since_delivery"] if order else None,
                        "item": item,
                    },
                )
            )

    record_tuple = tuple(records)
    return Dataset(DATASET_NAME, record_tuple, _generate_version(record_tuple))


class RefundDecision(Evaluator):
    name = "refund_decision"

    async def score(self, case: Record, output: dict) -> Score:
        expected = case.expectations.get("refund")
        if expected is None:
            return self.skipped("case has no expected refund decision")
        got = output.get("refund") is not None
        return self.result(float(got == expected), f"expected refund={expected}, got={got}")


class ReplyContains(Evaluator):
    name = "reply_contains"

    async def score(self, case: Record, output: dict) -> Score:
        expected = case.expectations.get("reply_contains")
        if expected is None:
            return self.skipped("case has no expected reply phrase")
        matched = expected.lower() in output.get("reply", "").lower()
        return self.result(float(matched), f"looking for {expected!r}")


def make_task(policy_days: int):
    def task(inputs: dict) -> dict:
        return run_support_agent(
            inputs["customer_message"], inputs["order_id"], policy_days=policy_days
        )

    return task


def evaluators_for(policy_days: int) -> list[Evaluator]:
    shared = [
        RefundDecision(),
        ReplyContains(),
        FieldMatch(expected_key="fields"),
        ToolCalled(),
    ]
    if policy_days == 30:
        return [
            *shared,
            ExactMatch(expected_key="answer", output_key="reply"),
            ToolArgsMatch(expected_key="expected_args"),
            ToolNotCalled(tools=["delete_account"]),
        ]
    return [
        *shared,
        Similarity(expected_key="answer", output_key="reply"),
        TokenF1(expected_key="answer", output_key="reply"),
        LLMJudge(
            client=FakeJudge(['{"score": 5, "reason": "matches the reference"}'], repeat_last=True),
            reference_key="answer",
            output_key="reply",
        ),
    ]


def store_dataset(client: AgentBench, dataset: Dataset) -> dict:
    try:
        client.create_new_dataset(dataset.name, dataset.version, dataset.to_payload())
        print(f"Created dataset {dataset.name}@{dataset.version}")
    except AgentBenchError as exc:
        if exc.status != 409:
            raise
        print(f"Dataset {dataset.name}@{dataset.version} already exists")
    return client.get_dataset(dataset.name, dataset.version)


def count_trace_spans(nodes: list[dict]) -> int:
    return sum(1 + count_trace_spans(node["children"]) for node in nodes)


def main(base_url: str) -> None:
    dataset = build_dataset()
    client = AgentBench(base_url)
    try:
        project = client.get_or_create_project(PROJECT_NAME)
        agentbench.init(base_url, project=PROJECT_NAME, client=client)
        experiment = client.get_or_create_experiment(project["id"], EXPERIMENT_NAME)
        stored_dataset = store_dataset(client, dataset)
        print(
            f"Loaded {len(stored_dataset['records'])} records from the database "
            f"for dataset version {stored_dataset['version']}"
        )

        # run_tracked creates the run, streams result cases, and marks it complete.
        local_runs = []
        for policy_days in (30, 60):
            evaluators = evaluators_for(policy_days)
            run = asyncio.run(
                run_tracked(
                    client,
                    dataset,
                    make_task(policy_days),
                    evaluators,
                    project=PROJECT_NAME,
                    experiment=EXPERIMENT_NAME,
                    name=f"refund-policy-{policy_days}-days",
                    config={"agent": "fake-support-agent", "policy_days": policy_days},
                    summarize=summarize,
                    concurrency=4,
                )
            )
            local_runs.append(run)
            print(f"Saved {run.run_id}: {len(run.cases)} cases, {run.n_errors} errors")

        # Reload both runs from storage so this comparison uses database-backed results.
        saved_runs = [load_run(client, run.run_id) for run in local_runs]
        diff = compare(*saved_runs)
        for run in saved_runs:
            print(
                f"{run.config['policy_days']}-day evaluators: "
                f"{', '.join(run.config['evaluators'])}"
            )
        print("Evaluator comparison (run-specific evaluators are missing on the other run):")
        for name, row in diff["evaluators"].items():
            mean_a = "n/a" if row["mean_a"] is None else f"{row['mean_a']:.2f}"
            mean_b = "n/a" if row["mean_b"] is None else f"{row['mean_b']:.2f}"
            delta = "n/a" if row["delta"] is None else f"{row['delta']:+.2f}"
            print(
                f"  {name:18} {mean_a} -> {mean_b} (delta {delta}; "
                f"{len(row['improved'])} improved, {len(row['regressed'])} regressed, "
                f"{len(row['missing'])} missing)"
            )
        refund_diff = diff["evaluators"]["refund_decision"]
        print(
            "Refund decision comparison "
            f"(30d={refund_diff['mean_a']:.2f}, 60d={refund_diff['mean_b']:.2f}, "
            f"delta={refund_diff['delta']:+.2f}): "
            f"{len(refund_diff['improved'])} improved, "
            f"{len(refund_diff['regressed'])} regressed"
        )

        runs_in_database = client.list_runs(project_id=project["id"], limit=10)
        experiments_in_database = client.list_experiments(project["id"])
        print(
            f"Database now has {len(runs_in_database)} project runs and "
            f"{len(experiments_in_database)} project experiments"
        )

        first_case = saved_runs[1].cases[0]
        trace = client.get_case_trace(saved_runs[1].run_id, first_case.case_id)
        trace_from_database = client.get_trace(first_case.trace_id)
        recent_traces = client.list_traces(project_id=project["id"], limit=3)
        print(
            f"Fetched trace {trace['id']} for case {first_case.case_id}; "
            f"its stored tree contains {count_trace_spans(trace_from_database['tree'])} spans "
            f"({len(recent_traces)} recent traces listed)"
        )
        print(f"Project: {client.list_projects(name=PROJECT_NAME)[0]['name']}")
        print(f"Experiment: {experiment['name']}")
    finally:
        set_exporter(None)
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url", nargs="?", default="http://localhost:8000")
    main(parser.parse_args().base_url)