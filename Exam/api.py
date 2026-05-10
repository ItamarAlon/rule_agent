from __future__ import annotations

import sys
from pathlib import Path

_EXAM_DIR = Path(__file__).resolve().parent
_ROOT = _EXAM_DIR.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_EXAM_DIR / "embedding"))
sys.path.insert(0, str(_EXAM_DIR))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from graph.rule_compare_graph import graph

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


@app.post("/check-rule")
def check_rule(request: RuleRequest):
    result = graph.invoke({
        "rule": {"text": request.text, "action": request.action},
        "retrieved_rules": [],
        "result": "",
        "final_output": "",
    })
    return {"result": result["final_output"]}
