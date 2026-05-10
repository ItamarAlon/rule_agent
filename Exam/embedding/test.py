import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "embedding"))

from embed_rules import get_rules_retriever

retriever = get_rules_retriever(k=10)

rule = {"text": "if risk_zone in_range [1, 2] then decline", "action": "decline"}
matches = retriever.retrieve(rule)

for match in matches:
    print(f"[{match.similarity:.3f}] {match.rule_id} | {match.action} | {match.text}")
