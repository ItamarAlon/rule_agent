from __future__ import annotations

import argparse
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from openai import OpenAI
from pgvector.psycopg import register_vector

__all__ = ["get_rules_retriever"]


@dataclass
class RuleDoc:
    rule_id: str
    text: str
    action: str
    tags: list[str]


@dataclass
class RuleMatch:
    rule_id: str
    text: str
    action: str
    tags: list[str]
    similarity: float


class RulesRetriever:
    """
    Retriever for embedded rules over rule_embeddings pgVector table.

    retrieve()         – nearest-neighbor RuleMatch list for a query
    retrieve_context() – concatenated rule text string for LLM consumption
    invoke()           – alias for retrieve(), mirrors LangChain retriever API
    """

    def __init__(self, cfg: dict, default_k: int = 5) -> None:
        self.cfg = cfg
        self.default_k = default_k
        self.client = _create_embedding_client(cfg)
        self.embedding_model = cfg["embedding_model"]

    def _embed(self, text: str) -> list[float]:
        return self.client.embeddings.create(
            model=self.embedding_model,
            input=text,
        ).data[0].embedding

    def retrieve(self, query: str, k: int | None = None) -> list[RuleMatch]:
        if not query.strip():
            raise ValueError("Query cannot be empty.")
        limit = k if k is not None else self.default_k
        qvec = _to_vector_literal(self._embed(query.strip()))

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

    def retrieve_context(self, query: str, k: int | None = None) -> str:
        matches = self.retrieve(query, k)
        if not matches:
            return "No rules found. Run embed_rules.py first."
        return "\n\n---\n\n".join(
            f"Rule {m.rule_id} [{m.action}]: {m.text}" for m in matches
        )

    def invoke(self, query: str) -> list[RuleMatch]:
        return self.retrieve(query)


# ---------------------------------------------------------------------------
# Config / client helpers
# ---------------------------------------------------------------------------

def load_config() -> dict:
    load_dotenv(Path(__file__).resolve().parent / ".env")
    openrouter_api_key = os.getenv("OPENROUTER_API_KEY")
    openai_api_key = os.getenv("OPENAI_API_KEY")
    api_key = openrouter_api_key or openai_api_key
    if not api_key:
        raise ValueError("Set OPENROUTER_API_KEY or OPENAI_API_KEY in your environment.")

    use_openrouter = bool(openrouter_api_key)
    default_embedding_model = (
        "openai/text-embedding-3-small" if use_openrouter else "text-embedding-3-small"
    )

    return {
        "db": {
            "host": os.getenv("PG_HOST", "127.0.0.1"),
            "port": int(os.getenv("PG_PORT", "5436")),
            "user": os.getenv("PG_USER", "rules_user"),
            "password": os.getenv("PG_PASSWORD", "rules_pass"),
            "dbname": os.getenv("PG_DATABASE", "rules_db"),
        },
        "embedding_model": os.getenv("EMBEDDING_MODEL", default_embedding_model),
        "embedding_dim": int(os.getenv("EMBEDDING_DIM", "1536")),
        "api_key": api_key,
        "use_openrouter": use_openrouter,
    }


def _create_embedding_client(cfg: dict) -> OpenAI:
    if cfg["use_openrouter"]:
        return OpenAI(api_key=cfg["api_key"], base_url="https://openrouter.ai/api/v1")
    return OpenAI(api_key=cfg["api_key"])


# ---------------------------------------------------------------------------
# JSONL loading  (structure: {id, text, action, tags})
# ---------------------------------------------------------------------------

def load_rules(path: Path) -> list[RuleDoc]:
    rules: list[RuleDoc] = []
    with open(path, encoding="utf-8") as f:
        for lineno, raw in enumerate(f, 1):
            raw = raw.strip()
            if not raw:
                continue
            obj = json.loads(raw)
            rules.append(RuleDoc(
                rule_id=obj["id"],
                text=obj["text"],
                action=obj["action"],
                tags=obj.get("tags", []),
            ))
    return rules


# ---------------------------------------------------------------------------
# pgVector table setup
# ---------------------------------------------------------------------------

def _ensure_table(conn: psycopg.Connection, embedding_dim: int) -> None:
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS rule_embeddings (
                rule_id      TEXT PRIMARY KEY,
                text         TEXT    NOT NULL,
                action       TEXT    NOT NULL,
                tags         JSONB   NOT NULL DEFAULT '[]'::jsonb,
                content_hash TEXT    NOT NULL,
                embedding    vector({embedding_dim}) NOT NULL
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
# Embedding utilities
# ---------------------------------------------------------------------------

def _embed_text(client: OpenAI, model: str, text: str) -> list[float]:
    return client.embeddings.create(model=model, input=text).data[0].embedding


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _to_vector_literal(values: list[float]) -> str:
    return "[" + ",".join(str(float(v)) for v in values) + "]"


# ---------------------------------------------------------------------------
# Public factory
# ---------------------------------------------------------------------------

def get_rules_retriever(k: int = 5) -> RulesRetriever:
    cfg = load_config()
    return RulesRetriever(cfg=cfg, default_k=k)


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Embed a JSONL rules file into pgVector. "
                    "Expected record structure: {id, text, action, tags}"
    )
    parser.add_argument(
        "rules_file",
        type=Path,
        help="Path to the JSONL rules file.",
    )
    args = parser.parse_args()

    rules_path: Path = args.rules_file.resolve()
    if not rules_path.exists():
        raise FileNotFoundError(f"Rules file not found: {rules_path}")

    cfg = load_config()
    client = _create_embedding_client(cfg)

    rules = load_rules(rules_path)
    print(f"Loaded {len(rules)} rules from {rules_path}")

    with psycopg.connect(**cfg["db"]) as conn:
        register_vector(conn)
        _ensure_table(conn, cfg["embedding_dim"])

        print(f"Embedding {len(rules)} rules...")
        with conn.cursor() as cur:
            for i, rule in enumerate(rules, 1):
                emb = _embed_text(client, cfg["embedding_model"], rule.text)
                if len(emb) != cfg["embedding_dim"]:
                    raise ValueError(
                        f"Embedding dimension mismatch: expected {cfg['embedding_dim']}, got {len(emb)}"
                    )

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
                        rule.rule_id,
                        rule.text,
                        rule.action,
                        json.dumps(rule.tags),
                        _content_hash(rule.text),
                        _to_vector_literal(emb),
                    ),
                )
                if i % 20 == 0 or i == len(rules):
                    print(f"  {i}/{len(rules)} done")
        conn.commit()

    print(f"\nDone. {len(rules)} rules embedded into rule_embeddings.")
    print("Retriever ready: call get_rules_retriever() from this module.")


if __name__ == "__main__":
    main()
