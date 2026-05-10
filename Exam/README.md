# Rule Checker

Checks insurance underwriting rules against a vector database and categorizes conflicts/overlaps using an LLM agent.

## Architecture

| Component | Tech | Default port |
|-----------|------|-------------|
| Frontend  | React + Vite | 3000 |
| Backend   | FastAPI + LangGraph | 8000 |
| Database  | PostgreSQL + pgvector | 5436 (local) / 5432 (Docker) |

---

## Option A — Docker Compose (recommended)

Runs everything (Postgres, embedder, backend, frontend) in one command.

**From the repo root** (`Agentic Exam/`):

```bash
docker compose up --build
```

The compose file expects `Exam/.env` to exist — copy `.env.example` and fill in your API key (see [Environment](#1-environment) below).  
After the embedder finishes, open **http://localhost:3000**.

To tear down and remove volumes:

```bash
docker compose down -v
```

---

## Option B — Run manually

### Prerequisites

- Python 3.11+
- Node.js 18+
- PostgreSQL with the [pgvector](https://github.com/pgvector/pgvector) extension running locally

### 1. Environment

Copy the example file and fill in your values:

```bash
cp Exam/.env.example Exam/.env
```

Then edit `Exam/.env` — at minimum set one API key:

```env
OPENROUTER_API_KEY=sk-or-...   # or OPENAI_API_KEY=sk-...
```

The default DB values match the Docker Compose setup and work out of the box for local dev.

### 2. Install Python dependencies

```bash
cd Exam
pip install -r requirements.txt
```

### 3. Embed rules

Run once to load the rules JSONL into pgvector. Already-embedded rules are skipped automatically.

```bash
cd Exam/embedding
python embed_file.py "../../_Task_/insurance_rules_dummy_100.jsonl"
```

### 4. Start the backend

```bash
cd Exam
uvicorn api:app --reload --port 8000
```

API available at **http://localhost:8000**.

### 5. Start the frontend

```bash
cd Exam/ui
# First time only:
npm install

npm run dev
```

UI available at **http://localhost:3000**.

The UI reads `VITE_API_URL` from `Exam/ui/.env` to locate the backend:

```env
VITE_API_URL=http://localhost:8000
```

This file is already present; only change it if you run the backend on a different host/port.

---

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/check-rule` | Check a rule for conflicts/duplicates |
| `POST` | `/apply-selection` | Add the input rule / remove selected rules from DB |

### `/check-rule` request body

```json
{
  "text": "if risk_zone in_range [1, 2] then decline",
  "action": "decline"
}
```

### `/apply-selection` request body

```json
{
  "input_rule": { "text": "...", "action": "..." },
  "selections": [
    { "rule_id": "r001", "text": "...", "action": "...", "tags": [], "keep": true }
  ]
}
```
