# Implementation progress

Last updated: 2026-12-04. Read this first when continuing in a new session, then inspect the code.

## Completed phases

| Phase | Scope | State |
|---|---|---|
| 1 | Architecture, repo structure, traceability, compose foundation | Done |
| 2 | auth-service, customer-service, api-gateway | Done, tested, run live |
| 3 | account-service, transaction-service | Done, tested, run live (PostgreSQL 16) |
| 4 | RabbitMQ outbox + notification-service (retry, DLQ) | Done, tested, run live (RabbitMQ 3.12) |
| 5 | document-service + Azure Blob adapter | Done, unit-tested with fake Blob; real Blob test is opt-in |
| 6 | Azure OpenAI client, embeddings, Qdrant, ingestion + retrieval | Done, tested with fake Azure + in-memory Qdrant |
| 7 | Chat, function calling, prompt templates, JSON validation | Done, tested |
| 8 | Guardrails, audit, token tracking, rate limiting, escalation | Done, tested; injection + masking verified live |
| 9 | Experiment framework E0–E5, evaluation set, sample documents | Framework done and dry-run; **real results pending Azure** |
| 10 | Frontend (customer + admin), Compose, docs, Postman, OpenAPI | Done; frontend built and screenshotted against live backend |

## Tests executed (build environment)

* `pytest` per service: **143 passed, 4 skipped** (skipped = real-Azure integration tests).
* `scripts/smoke_test.py` against all services running natively on PostgreSQL + RabbitMQ through the gateway:
  26/27 — the only failure is the AI service reporting DEGRADED because Qdrant could not be run in the build
  sandbox (it runs as a container in Compose).
* `docker compose config` validates. Images were **not** built in the build environment (no Docker daemon).
* Frontend `npm run build` succeeds; pages rendered with Playwright against the live backend.

## Known gaps / next steps (in order)

1. `cp .env.example .env` via `python scripts/generate_secrets.py`; add Azure values.
2. `docker compose up --build` — first real container build; fix anything environment-specific.
3. `python scripts/upload_sample_docs.py` → capture Blob container screenshot, ingestion logs, Qdrant counts (D6).
4. `RUN_AZURE_INTEGRATION=1` integration tests (AI + document service).
5. `python scripts/smoke_test.py --with-ai`.
6. Run experiments (E0 first; adjust `SIMILARITY_THRESHOLD` if needed), fill `docs/05-experiments.md` results,
   conclusions and final configuration; fill the cost table in `docs/02-llm-fundamentals.md`.
7. `git init`, commit per phase, push; rehearse the demo script in the README.
