from pathlib import Path

from embed_rules import embed_rules_file


def embed_file(path: str | Path) -> None:
    """Embed a JSONL rules file into pgVector. Expected structure: {id, text, action, tags}"""
    embed_rules_file(path)


if __name__ == "__main__":
    embed_file("_Task_/insurance_rules_dummy_100.jsonl")