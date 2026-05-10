from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from openai import OpenAI
from pgvector.psycopg import register_vector

__all__ = ["get_rules_retriever", "embed_rules_file", "embed_single_rule", "delete_rule"]

_DIR = Path(__file__).resolve().parent.parent


@dataclass
class RuleMatch:
    rule_id: str
    text: str
    action: str
    tags: list[str]
    similarity: float


# ---------------------------------------------------------------------------
# Retriever
# ---------------------------------------------------------------------------

class RulesRetriever:
    """
    Retrieve similar rules from the pgVector rule_embeddings table.

    retrieve() accepts either:
      - a rule JSON dict  e.g. {"id": "r001", "text": "...", "action": "decline", "tags": [...]}
      - a plain string query
    Similarity is computed against the embedded rule text.
    """

    def __init__(self, cfg: dict, default_k: int = 5) -> None:
        self.cfg = cfg
        self.default_k = default_k
        self.client = _make_client(cfg)
        self.model = cfg["embedding_model"]

    def _embed(self, text: str) -> list[float]:
        return self.client.embeddings.create(model=self.model, input=text).data[0].embedding

    def _query_text(self, rule: str | dict) -> str:
        if isinstance(rule, dict):
            text = rule.get("text", "")
            # Strip the action from the text so retrieval is condition-only.
            # This ensures opposite-action rules rank equally by condition similarity.
            condition = re.split(r"\s+then\s+", text, maxsplit=1)[0] if text else ""
            return condition or text or json.dumps(rule)
        return rule

    def retrieve(self, rule: str | dict, k: int | None = None) -> list[RuleMatch]:
        """
        Return the k most similar rules from the vector store.

        `rule` can be:
          - a plain string  – used directly as the search query
          - a rule dict with the following fields:
              "text"   (required) – the rule condition, e.g. "if risk_zone in_range [1, 2] then decline"
              "action" (required) – the outcome, e.g. "decline" / "approve_standard"
              "tags"   (optional) – list of category tags, e.g. ["risk_zone", "range"]
              "id"     (optional) – not used for retrieval

            Example:
              {"text": "if risk_zone in_range [1, 2] then decline", "action": "decline"}
        """
        text = self._query_text(rule)
        if not text.strip():
            raise ValueError("Query cannot be empty.")
        limit = k if k is not None else self.default_k
        qvec = _to_vector_literal(self._embed(text.strip()))

        with psycopg.connect(**self.cfg["db"]) as conn:
            register_vector(conn)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        rule_id,
                        text,
                        action,
                        tags,
                        1 - (embedding <=> %s::vector) AS similarity
                    FROM rule_embeddings
                    ORDER BY embedding <=> %s::vector
                    LIMIT %s;
                    """,
                    (qvec, qvec, limit),
                )
                rows = cur.fetchall()

        return [
            RuleMatch(
                rule_id=row[0],
                text=row[1],
                action=row[2],
                tags=row[3] if isinstance(row[3], list) else json.loads(row[3]),
                similarity=float(row[4]),
            )
            for row in rows
        ]

    def invoke(self, rule: str | dict) -> list[RuleMatch]:
        return self.retrieve(rule)


# ---------------------------------------------------------------------------
# Config / client
# ---------------------------------------------------------------------------

def _load_config() -> dict:
    load_dotenv(_DIR / ".env")
    api_key = os.getenv("OPENROUTER_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("Set OPENROUTER_API_KEY or OPENAI_API_KEY in your environment.")
    use_openrouter = bool(os.getenv("OPENROUTER_API_KEY"))
    return {
        "db": {
            "host": os.getenv("PG_HOST", "127.0.0.1"),
            "port": int(os.getenv("PG_PORT", "5436")),
            "user": os.getenv("PG_USER", "rules_user"),
            "password": os.getenv("PG_PASSWORD", "rules_pass"),
            "dbname": os.getenv("PG_DATABASE", "rules_db"),
        },
        "api_key": api_key,
        "use_openrouter": use_openrouter,
        "embedding_model": os.getenv(
            "EMBEDDING_MODEL",
            "openai/text-embedding-3-small" if use_openrouter else "text-embedding-3-small",
        ),
        "embedding_dim": int(os.getenv("EMBEDDING_DIM", "1536")),
    }


def _make_client(cfg: dict) -> OpenAI:
    if cfg["use_openrouter"]:
        return OpenAI(api_key=cfg["api_key"], base_url="https://openrouter.ai/api/v1")
    return OpenAI(api_key=cfg["api_key"])


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def _to_vector_literal(values: list[float]) -> str:
    return "[" + ",".join(str(float(v)) for v in values) + "]"


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _load_rules(path: Path) -> list[dict]:
    rules = []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            raw = raw.strip()
            if raw:
                rules.append(json.loads(raw))
    return rules


def _ensure_table(conn: psycopg.Connection, dim: int) -> None:
    with conn.cursor() as cur:
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS rule_embeddings (
                rule_id      TEXT PRIMARY KEY,
                text         TEXT  NOT NULL,
                action       TEXT  NOT NULL,
                tags         JSONB NOT NULL DEFAULT '[]'::jsonb,
                content_hash TEXT  NOT NULL,
                embedding    vector({dim}) NOT NULL
            );
            """
        )
        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS rule_embeddings_vec_idx
            ON rule_embeddings
            USING ivfflat (embedding vector_cosine_ops)
            WITH (lists = 10);
            """
        )
    conn.commit()


# ---------------------------------------------------------------------------
# Public factory
# ---------------------------------------------------------------------------

def embed_single_rule(rule: dict) -> str:
    """Embed a single rule dict (structure: {text, action, tags}) into pgVector.
    A unique id is generated automatically. Returns the generated rule_id.
    """
    rule_id = f"rule_{uuid.uuid4().hex[:8]}"
    cfg = _load_config()
    client = _make_client(cfg)

    with psycopg.connect(**cfg["db"]) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
        conn.commit()
        register_vector(conn)
        _ensure_table(conn, cfg["embedding_dim"])

        emb = client.embeddings.create(
            model=cfg["embedding_model"], input=rule["text"]
        ).data[0].embedding

        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO rule_embeddings
                    (rule_id, text, action, tags, content_hash, embedding)
                VALUES (%s, %s, %s, %s::jsonb, %s, %s)
                ON CONFLICT (rule_id) DO UPDATE
                    SET text         = EXCLUDED.text,
                        action       = EXCLUDED.action,
                        tags         = EXCLUDED.tags,
                        content_hash = EXCLUDED.content_hash,
                        embedding    = EXCLUDED.embedding;
                """,
                (
                    rule_id,
                    rule["text"],
                    rule["action"],
                    json.dumps(rule.get("tags", [])),
                    _content_hash(rule["text"]),
                    _to_vector_literal(emb),
                ),
            )
        conn.commit()

    print(f"Embedded rule {rule_id}: {rule['text']}")
    return rule_id


def delete_rule(rule_id: str) -> None:
    """Remove a rule from pgVector by its rule_id."""
    cfg = _load_config()
    with psycopg.connect(**cfg["db"]) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM rule_embeddings WHERE rule_id = %s;", (rule_id,))
        conn.commit()
    print(f"Deleted rule {rule_id}")


def _existing_rule_ids(conn: psycopg.Connection, ids: list[str]) -> set[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT rule_id FROM rule_embeddings WHERE rule_id = ANY(%s);",
            (ids,),
        )
        return {row[0] for row in cur.fetchall()}


def embed_rules_file(path: str | Path) -> None:
    """Embed a JSONL rules file (structure: {id, text, action, tags}) into pgVector.
    Rules whose rule_id is already in the DB are skipped.
    """
    rules_path = Path(path).resolve()
    if not rules_path.exists():
        raise FileNotFoundError(f"File not found: {rules_path}")

    cfg = _load_config()
    client = _make_client(cfg)
    rules = _load_rules(rules_path)
    print(f"Loaded {len(rules)} rules from {rules_path}")

    with psycopg.connect(**cfg["db"]) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
        conn.commit()
        register_vector(conn)
        _ensure_table(conn, cfg["embedding_dim"])

        all_ids = [r["id"] for r in rules]
        already_embedded = _existing_rule_ids(conn, all_ids)
        to_embed = [r for r in rules if r["id"] not in already_embedded]

        if not to_embed:
            print(f"All {len(rules)} rules already embedded. Skipping.")
            return

        print(f"{len(already_embedded)} already embedded, embedding {len(to_embed)} new rules...")
        with conn.cursor() as cur:
            for i, rule in enumerate(to_embed, 1):
                emb = client.embeddings.create(
                    model=cfg["embedding_model"], input=rule["text"]
                ).data[0].embedding

                cur.execute(
                    """
                    INSERT INTO rule_embeddings
                        (rule_id, text, action, tags, content_hash, embedding)
                    VALUES (%s, %s, %s, %s::jsonb, %s, %s)
                    ON CONFLICT (rule_id) DO NOTHING;
                    """,
                    (
                        rule["id"],
                        rule["text"],
                        rule["action"],
                        json.dumps(rule.get("tags", [])),
                        _content_hash(rule["text"]),
                        _to_vector_literal(emb),
                    ),
                )
                if i % 20 == 0 or i == len(to_embed):
                    print(f"  {i}/{len(to_embed)} done")
        conn.commit()

    print(f"\nDone. {len(to_embed)} new rules embedded ({len(already_embedded)} skipped).")


def get_rules_retriever(k: int = 5) -> RulesRetriever:
    cfg = _load_config()
    return RulesRetriever(cfg=cfg, default_k=k)


# ---------------------------------------------------------------------------
# CLI  –  python embed_rules.py path/to/rules.jsonl
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Embed a JSONL rules file into pgVector. "
                    "Expected record structure: {id, text, action, tags}"
    )
    parser.add_argument("rules_file", type=Path, help="Path to the JSONL rules file.")
    args = parser.parse_args()

    rules_path: Path = args.rules_file.resolve()
    if not rules_path.exists():
        raise FileNotFoundError(f"Rules file not found: {rules_path}")

    embed_rules_file(rules_path)
    print("Retriever ready: call get_rules_retriever() from this module.")


if __name__ == "__main__":
    main()
