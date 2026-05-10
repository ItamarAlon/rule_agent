import os
import sys
from pathlib import Path

from embed_rules import embed_rules_file


def embed_file(path: str | Path) -> None:
    """Embed a JSONL rules file into pgVector. Expected structure: {id, text, action, tags}"""
    embed_rules_file(path)


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("RULES_FILE")
    if not path:
        print("Usage: python embed_file.py <path>  OR set RULES_FILE env var")
        sys.exit(1)
    embed_file(path)
