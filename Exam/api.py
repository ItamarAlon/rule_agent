from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

_EXAM_DIR = Path(__file__).resolve().parent
_ROOT = _EXAM_DIR.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_EXAM_DIR / "embedding"))
sys.path.insert(0, str(_EXAM_DIR))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from graph.rule_compare_graph import graph
from embedding.embed_rules import embed_single_rule, delete_rule

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class RuleRequest(BaseModel):
    text: str
    action: str


class RuleSelection(BaseModel):
    rule_id: Optional[str]
    text: str
    action: str
    tags: list[str] = []
    keep: bool


class ApplyRequest(BaseModel):
    input_rule: RuleRequest
    selections: list[RuleSelection]


@app.post("/check-rule")
def check_rule(request: RuleRequest):
    result = graph.invoke({
        "rule": {"text": request.text, "action": request.action},
        "retrieved_rules": [],
        "result": "",
        "final_output": "",
        "matches": [],
    })
    return {
        "summary": result["final_output"],
        "matches": result["matches"],
    }


@app.post("/apply-selection")
def apply_selection(request: ApplyRequest):
    added = []
    removed = []

    for sel in request.selections:
        if not sel.keep and sel.rule_id:
            delete_rule(sel.rule_id)
            removed.append(sel.rule_id)

    # Add input rule if user checked it
    input_checked = next(
        (s for s in request.selections if s.rule_id is None and s.keep), None
    )
    if input_checked:
        rule_id = embed_single_rule({
            "text": input_checked.text,
            "action": input_checked.action,
            "tags": input_checked.tags,
        })
        added.append(rule_id)

    return {"added": added, "removed": removed}
