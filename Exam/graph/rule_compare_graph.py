from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Optional

_EXAM_DIR = Path(__file__).resolve().parent.parent   # Exam/
_ROOT = _EXAM_DIR.parent                             # repo root
sys.path.insert(0, str(_ROOT))                       # agent_wrap, get_key, etc.
sys.path.insert(0, str(_EXAM_DIR / "embedding"))     # embed_rules
sys.path.insert(0, str(_EXAM_DIR))                   # CompareAgent

from typing_extensions import TypedDict
from langgraph.graph import StateGraph, START, END

from embedding.embed_rules import get_rules_retriever
from CompareAgent.Agent import CompareAgent


class State(TypedDict):
    rule: dict
    retrieved_rules: list[dict]
    result: str
    final_output: str
    matches: list[dict]   # structured list for the UI checkbox panel


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_result(raw: str) -> list[dict]:
    collected = []
    for match in re.finditer(r"```(?:json)?\s*([\s\S]*?)\s*```", raw):
        try:
            data = json.loads(match.group(1))
            if isinstance(data, list):
                return data          # array in a code block — ideal case
            if isinstance(data, dict):
                collected.append(data)   # single object per code block
        except json.JSONDecodeError:
            continue
    if collected:
        return collected
    # Fall back: try parsing the whole string
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else [data]
    except json.JSONDecodeError:
        return []


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

def retrieve(state: State) -> dict:
    retriever = get_rules_retriever(k=5)
    matches = retriever.retrieve(state["rule"])
    return {
        "retrieved_rules": [
            {"text": m.text, "action": m.action} for m in matches
        ]
    }


def compare(state: State) -> dict:
    agent = CompareAgent()
    result = agent.run(
        input_rule=state["rule"],
        rules_to_compare=state["retrieved_rules"],
    )
    return {"result": result}


def _cat(item: dict) -> str:
    return item.get("categorization", "").lower()


def evaluate(state: State) -> dict:
    items = _parse_result(state["result"])

    if not items:
        return {"final_output": state["result"], "matches": []}

    # Exact match — rule already exists, nothing to add
    for item in items:
        if "exact" in _cat(item):
            rule = item.get("rule", {})
            return {
                "final_output": f'Rule already exists: "{rule.get("text", "")}". No changes needed.',
                "matches": [],
            }

    # Collect all non-"No Match" items
    relevant = [item for item in items if "no match" not in _cat(item)]

    if not relevant:
        return {"final_output": "No matching rules found.", "matches": []}

    # Build structured matches list for the UI
    matches = [
        {
            "rule_id": item.get("rule_id"),          # may be None for retrieved rules
            "text": item.get("rule", {}).get("text", ""),
            "action": item.get("rule", {}).get("action", ""),
            "categorization": item.get("categorization", "Unknown"),
            "reason": item.get("reason", ""),
            "checked": True,                          # existing rules are kept by default
        }
        for item in relevant
    ]

    # Text summary
    lines = [
        f'  [{m["categorization"]}] "{m["text"]}" — {m["reason"]}'
        for m in matches
    ]

    return {
        "final_output": "Comparison results:\n" + "\n\n".join(lines),
        "matches": matches,
    }


# ---------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------

graph = (
    StateGraph(State)
    .add_node("retrieve", retrieve)
    .add_node("compare", compare)
    .add_node("evaluate", evaluate)
    .add_edge(START, "retrieve")
    .add_edge("retrieve", "compare")
    .add_edge("compare", "evaluate")
    .add_edge("evaluate", END)
    .compile()
)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    _RULES_FILE = _ROOT / "_Task_" / "insurance_rules_dummy_100.jsonl"

    all_rules: list[dict] = []
    with open(_RULES_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                all_rules.append(json.loads(line))

    test_rules = [
        # Exact match — identical to r001
        {"text": "if risk_zone in_range [1, 2] then decline", "action": "decline"},
        # Opposite — flipped action of r007
        {"text": "if driver_country is france then decline", "action": "decline"},
        # High severity — r002 covers range [3,4]; this is a subset [3,3]
        {"text": "if driver_country is israel then decline", "action": "decline"},
        # Low severity — broader than r015 (commercial_heavy)
        {"text": "if vehicle_class is heavy then decline", "action": "decline"}
    ]

    for rule in test_rules:
        print(f"\n{'=' * 60}")
        print(f"Input: {rule['text']}")
        print("=" * 60)
        result = graph.invoke({"rule": rule, "retrieved_rules": [], "result": "", "final_output": "", "matches": []})
        print(result["final_output"])
