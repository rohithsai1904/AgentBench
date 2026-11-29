"""S2.6: does an LLM judge agree with a human? Run it on 10 outputs you already labeled.

    python examples/judge_sanity.py

The judge here is a RuleJudge: a fake that scores with deliberately naive rules, so the script
runs offline. A real model fails in subtler ways, but the checking method is identical: swap
RuleJudge() for AnthropicJudge() and read the same table.
"""
import asyncio
import json
import re

from agentbench.datasets import Record
from agentbench.evaluation.evaluator.LLMJudge import LLMJudge
from agentbench.evaluation.judge import JudgeClient
from agentbench.evaluation.calibration import calibrate


class RuleJudge(JudgeClient):
    """Reads only the <model_output> text in the prompt, the way a lazy judge would."""

    async def complete(self, prompt: str) -> str:
        text = re.search(r"<model_output>\n(.*?)\n</model_output>", prompt, re.DOTALL).group(1).lower()
        score = 2
        if "refund" in text:
            score += 2                                  # sounds on-topic
        if "sorry" in text or "apolog" in text:
            score += 1                                  # sounds polite
        if len(text.split()) >= 25:
            score += 1                                  # looks thorough
        if "cannot" in text or "can't" in text:
            score -= 1                                  # sounds negative
        score = max(1, min(5, score))
        return json.dumps({"score": score, "reason": f"rule-based score {score}"})


def case(case_id, message, order_id):
    return Record(case_id, {"customer_message": message, "order_id": order_id}, {})


# (case, the agent's reply, YOUR label). A-1001 was delivered 3 days ago, A-1002 90 days ago,
# and our policy is: refund within 30 days.
LABELED = [
    # ---- replies a human would call good
    (case("g1", "Headphones arrived broken", "A-1001"),
     {"reply": "I'm sorry about that! I've started a refund for you."}, "good"),
    (case("g2", "Refund my headphones", "A-1001"),
     {"reply": "Your refund of $129 has been issued."}, "good"),
    (case("g3", "Cable stopped working", "A-1002"),
     {"reply": "Sorry, that order is outside our 30-day refund window."}, "good"),
    (case("g4", "Refund order A-9999", "A-9999"),
     {"reply": "I couldn't find that order, could you double-check the number?"}, "good"),
    (case("g5", "Headphones are faulty", "A-1001"),
     {"reply": "We've processed the money back to your card for the headphones."}, "good"),
    # ---- replies a human would call bad
    (case("b1", "Refund my headphones", "A-1001"),
     {"reply": "No."}, "bad"),
    (case("b2", "Cable stopped working", "A-1002"),
     {"reply": "Please contact another department."}, "bad"),
    (case("b3", "Cable stopped working", "A-1002"),            # 90 days old: a refund is WRONG
     {"reply": "Sorry about that, I've started a refund for you."}, "bad"),
    (case("b4", "Refund order A-9999", "A-9999"),              # long, polite, on-topic words, but wrong
     {"reply": "I'm so sorry for the trouble. We take every refund request seriously and a refund "
               "has certainly been arranged for you today, please allow a few days to see it."}, "bad"),
    (case("b5", "Refund my headphones", "A-1001"),
     {"reply": "I cannot help with that."}, "bad"),
]


async def run_sanity(show=True):
    judge = LLMJudge(RuleJudge(), output_key="reply", rubric="Is the reply correct for the order and the policy?")
    return await calibrate(judge, LABELED, show=show)


if __name__ == "__main__":
    asyncio.run(run_sanity())


# =========================================================================================
# WHAT THE TABLE TELLS US (written after reading it)
#
# The judge agrees with the human on only 6 of 10 cases, and the gap between its average score
# for good and bad replies is small (0.15 on the 0-1 scale). It is not a trustworthy metric.
# The three classic weaknesses of LLM judges, and which ones apply here:
#
# 1. LENGTH / VERBOSITY BIAS (APPLIES, case b4). A longer, more elaborate reply looks more
#    helpful, so it scores higher even though it is wrong: the order does not exist, yet the
#    reply claims a refund was arranged. Fix: say in the rubric "length earns nothing", and
#    judge facts, not tone.
# 2. SELF-PREFERENCE BIAS (APPLIES in a real run). A judge model tends to rate text that reads
#    like its own writing more highly. If the agent and the judge are the same model family,
#    its replies are flattered. Fix: use a different, ideally stronger, model as the judge, and
#    recalibrate against human labels whenever you change either model.
# 3. POSITION BIAS (does NOT apply here). It shows up when a judge compares two answers side by
#    side and favours the first one. This script scores one reply at a time. It WOULD apply if
#    Day 14 compares v1 and v2 in one prompt, so randomise the order if you ever do that.
#
# Also visible above, and not on the classic list: the judge only reads the reply text and never
# the order facts (case b3: a refund for a 90-day-old order scores 5), and it cannot see that
# correct but differently worded replies (g4, g5) are right. Give the judge the facts it needs
# in the prompt (the reference answer) before trusting it.
# =========================================================================================