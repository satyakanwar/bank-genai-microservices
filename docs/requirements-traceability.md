# Requirements traceability

Status legend:
* **✅ Verified** — implemented and passing automated tests **and** exercised live through the gateway on PostgreSQL + RabbitMQ.
* **✅ Tested** — implemented and passing automated tests (external Azure calls mocked); live check needs your Azure resources.
* **⏳ Needs Azure run** — implemented; evidence can only be produced with your Azure OpenAI / Blob credentials.
* **⏳ Your action** — a deliverable only you can complete (screenshots, Git history, presentation).

Paths are relative to the repository root; `svc/` = `services/`.

## Architecture & platform (Section 3, 5.6)

| ID | Requirement | Implementation | Endpoint / component | Test | Status |
|---|---|---|---|---|---|
| A1 | 8 microservices, own codebase & container | `svc/*/`, one Dockerfile each | — | `docker compose config` | ✅ Verified |
| A2 | Own data store per service, no shared DB | 7 Postgres containers + Blob + Qdrant (`docker-compose.yml`) | — | compose config; migrations per service | ✅ Verified |
| A3 | Gateway: routing, token validation, rate limit | `svc/api-gateway/app/{main,config,auth,ratelimit}.py` | all routes | `test_gateway.py` (12) | ✅ Verified |
| A4 | REST with timeouts + clear errors | `app/core/http_client.py` (5 s default, 504/503 codes) | — | `test_upstream_down_returns_503` | ✅ Verified |
| A5 | Transfer publishes event consumed by notification | outbox `svc/transaction-service/app/services.py`, `app/core/events.py`; consumer `svc/notification-service/app/consumer.py` | RabbitMQ `bank.events` | smoke B6; `test_completed_transfer_writes_outbox_event_without_waiting` | ✅ Verified |
| A6 | `/health` + structured JSON errors everywhere | `app/core/app_factory.py`, `app/core/errors.py` | `GET /health`, `/health/services` | `test_health`, smoke step 1 | ✅ Verified |
| A7 | Correlation ID logged by every service | `app/core/middleware.py`, `logging.py`, propagated in `http_client.py`, AMQP `correlation_id` | header `X-Correlation-ID` | traced live gateway→transaction→account→notification | ✅ Verified |
| A8 | Separate per-service DB migrations | `svc/*/alembic/versions/0001_initial.py` | `alembic upgrade head` on start | ran on PostgreSQL 16 | ✅ Verified |

## Core banking (Section 4)

| ID | Requirement | Implementation | Endpoint | Test | Status |
|---|---|---|---|---|---|
| B1 | Register/login, JWT; 401 without / 200 with token | `svc/auth-service/app/routers/auth.py`, `services.py` (bcrypt, jti) | `POST /auth/register`, `/auth/login`, `/auth/logout`, `/auth/me` | `test_auth.py` (11); smoke | ✅ Verified |
| B1a | Roles CUSTOMER/ADMIN, controlled admin provisioning | admin seeded from env; `POST /auth/admin/users` admin-only | — | `test_customer_cannot_create_admin` | ✅ Verified |
| B1b | Logout / token invalidation | jti denylist + gateway cache eviction | `POST /auth/logout` | `test_validate_and_logout_revokes_token`; smoke | ✅ Verified |
| B2 | Profile; open savings/current; number generated; balance 0 | `svc/customer-service/…/customers.py`; `svc/account-service/app/{routers/accounts,services}.py` (12-digit Luhn) | `POST /customers`, `GET /customers/me`, `POST /accounts`, `GET /accounts`, `GET /accounts/{id}` | `test_customers.py` (8), `test_accounts.py` (9); smoke | ✅ Verified |
| B3 | Deposit/withdraw; overdraft rejected with clear message | `svc/transaction-service/app/services.py` + account-service `apply_movement` | `POST /transactions/deposit`, `/withdraw` | `test_withdraw_above_balance_rejected…`; smoke | ✅ Verified |
| B4 | Atomic transfer; same requestId never double-debits | single DB tx + `SELECT … FOR UPDATE`; unique `request_id` + unique `idempotency_key` | `POST /transactions/transfer` | `test_duplicate_request_id…`, `test_timeout_leaves_pending…`; smoke: 5 concurrent duplicates, 20 parallel withdrawals | ✅ Verified |
| B5 | Statement with date filter, newest first, running balance | `routers/transactions.py::statement` | `GET /accounts/{id}/statement?from=&to=` | `test_statement_newest_first…`; smoke | ✅ Verified |
| B6 | Notification recorded, transfer API not waiting | outbox + consumer, retries ×3, DLQ | `GET /notifications` | `test_notifications.py` (6); smoke (live RabbitMQ) | ✅ Verified |
| B7 | Only own data; other customer → 403 | ownership checks in account/transaction/customer services | — | cross-customer tests in 4 services; smoke | ✅ Verified |
| B8 | Immutable ledger | PG trigger blocks UPDATE/DELETE on `ledger_entries` | — | verified with psql (UPDATE/DELETE rejected) | ✅ Verified |
| B9 | Money as Decimal/NUMERIC | `Numeric(18,2)`, `Decimal` schemas, `decimal_places=2` validation | — | `test_amount_validation` | ✅ Verified |

## Generative AI (Section 5)

| ID | Requirement | Implementation | Endpoint / file | Test | Status |
|---|---|---|---|---|---|
| G1.1 | Use-case note (≥3 use cases; value, data, risk; what AI must not do) | `docs/01-use-cases.md` | — | — | ✅ Done |
| G2.1 | Log prompt/completion/total tokens per call from `usage` | `llm/azure_client.py`, `governance.make_recorder`, `ai_model_calls` | `GET /ai/admin/usage`; `usage` in every response | `test_policy_answer_with_citation_tokens_and_audit` | ✅ Tested |
| G2.2 | Max input size (limit stated) | `MAX_INPUT_CHARS=2000` → 422 | `/ai/chat` | `test_rate_limit_and_input_limit` | ✅ Verified |
| G2.3 | Configurable temperature/top_p/max_tokens, values explained | `config.py`, `.env.example`, `docs/02` | — | — | ✅ Done |
| G2.4 | Cost per 1,000 questions from token logs at current price | `routers/admin.py::usage` (prices from env, never invented) | `GET /ai/admin/usage` | `test_admin_monitoring_endpoints` | ⏳ Needs Azure run (+ look up prices) |
| G2.5 | Note on context window, tokens, hallucination, grounding | `docs/02-llm-fundamentals.md` | — | — | ✅ Done |
| G3.1 | Azure OpenAI chat completions from env config | `llm/azure_client.py` | — | `test_azure_integration.py` (real, opt-in) | ⏳ Needs Azure run |
| G3.2 | Versioned prompt files | `prompts/*.txt` | `GET /ai/admin/prompts` | `test_prompt_templates_are_versioned` | ✅ Tested |
| G3.3 | System prompt: role, tone, scope, refusal, "answer only from context" | `prompts/system_prompt_v1.txt` | — | — | ✅ Done |
| G3.4 | Few-shot in ≥1 template | `prompts/policy_qa_v1.txt` (3 examples) | — | E1 | ✅ Done |
| G3.5 | Structured JSON validated before return | `guardrails/output.PolicyAnswer` | `/ai/chat` | `test_json_schema_validation`, `test_invalid_json_twice_fails_safe` | ✅ Tested |
| G3.6 | Function calling `get_recent_transactions` with ownership validation | `tools/transactions.py`, `assistant._explain` | `POST /ai/explain-transactions` | `test_explain_uses_tool_call_with_ownership`, `test_model_cannot_select_another_customers_account` | ✅ Tested |
| G3.7 | 429 / timeout / content-filter handling with retry & back-off | `azure_client._with_retries` | — | 5 error-handling tests | ✅ Tested |
| G4.1 | ≥5 documents uploaded via document-service to `bank-policies` | `sample-docs/` (5 + demo doc), `scripts/upload_sample_docs.py`, document-service | `POST /documents` | `test_documents.py` (13), `test_blob_integration.py` (real, opt-in) | ⏳ Needs Azure run (+ screenshot) |
| G4.2 | Read blob, extract, chunk with overlap, metadata | `rag/{blob_reader,extract,chunker,ingestion}.py` | `POST /ai/ingest` | `test_rag.py` (extract PDF/DOCX/TXT, chunking, metadata) | ✅ Tested |
| G4.3 | Embeddings stored in vector DB with metadata | `rag/vector_store.py` (Qdrant) | `GET /ai/admin/vector-stats` | `test_ingest_creates_vectors_with_metadata` | ✅ Tested |
| G4.4 | Re-ingestion without duplicates | content hash, deterministic ids, delete outdated | `POST /ai/ingest` | 3 re-ingestion tests | ✅ Tested |
| G4.5 | Embed question, top-k | `rag/retriever.py` | `/ai/chat` | `test_retrieval_threshold` | ✅ Tested |
| G4.6 | Prompt from template with retrieved chunks | `assistant._policy_answer`, `build_context` | — | asserted in assistant test | ✅ Tested |
| G4.7 | Answer with citations (document + page) | `validate_citations` | `/ai/chat` → `sources` | `test_policy_answer_with_citation…` | ✅ Tested |
| G4.8 | Below threshold → safe "not found", no model call | `assistant._policy_answer` | `/ai/chat` | `test_not_found_does_not_call_chat_model` | ✅ Tested |
| G4.9 | Evidence: blob screenshot, ingestion logs, collection count, 10 cited Q&As, 2 not-found | admin UI pages, logs, `run_experiments.py` raw output | — | — | ⏳ Needs Azure run (+ screenshots) |
| G5.1 | E1–E5, one variable at a time | `scripts/run_experiments.py` (+ E0 threshold calibration) | — | dry-run with stub client | ⏳ Needs Azure run |
| G5.2 | Evaluation set ≥10 Qs incl. 2 unanswerable, 2 attacks | `eval/questions.json` (18), `eval/expected_answers.json` | — | — | ✅ Done |
| G5.3 | Experiment log + recommended configuration | `eval/results/experiment_log.csv`, `docs/05-experiments.md` | — | — | ⏳ Needs Azure run |
| G6.1 | PII masking (card, Aadhaar, phone, email) before model & logs | `guardrails/pii.py` | — | 9 PII tests + storage test | ✅ Verified (live: card masked in audit) |
| G6.2 | Injection detection, block, log | `guardrails/injection.py` | — | 12 tests | ✅ Verified (live) |
| G6.3 | Scope check (non-banking, actions) | `guardrails/scope.py` | — | 9 + 4 tests | ✅ Tested |
| G6.4 | Grounding: no source, no answer | `validate_citations` + suppression | — | `test_fabricated_citation_means_no_answer` | ✅ Tested |
| G6.5 | Azure content filter handled | `azure_client`, `assistant._llm_error` | — | `test_content_filter_handled_gracefully` | ✅ Tested |
| G6.6 | No leakage; tools scoped to user | `tools/transactions.py`, `redact_output` | — | tool-scope tests | ✅ Tested |
| G6.7 | Disclaimer on responses | `guardrails/output.DISCLAIMER` | every response | asserted | ✅ Tested |
| G6.8 | Audit log for every AI request (fields per spec, no raw PII) | `governance.write_audit`, `ai_audit_logs` | `GET /ai/admin/audit-logs` | storage test; live row in `docs/06` | ✅ Verified |
| G6.9 | Per-user AI rate limit | `governance.PerUserRateLimiter` | 429 `AI_RATE_LIMITED` | `test_rate_limit_and_input_limit` | ✅ Tested |
| G6.10 | Human escalation (low confidence / user asks) | `governance.escalate`, `ai_escalations` | `GET /ai/admin/escalations` | 2 tests | ✅ Tested |
| G6.11 | Responsible-AI note | `docs/06-governance.md` | — | — | ✅ Done |

## Deployment & deliverables (5.6, Section 6)

| ID | Requirement | Implementation | Status |
|---|---|---|---|
| D1 | Working app, all services running locally | `docker-compose.yml` (19 containers) | ⏳ Your action: `docker compose up --build` (no Docker daemon in my build environment; all services were run natively on PostgreSQL + RabbitMQ instead) |
| D2 | Architecture document | `docs/architecture.md` | ✅ Done |
| D3 | API collection | `postman/` (56 requests) + `docs/openapi/*.json` | ✅ Done |
| D4 | Compose, Dockerfiles, `.env.example`, README | repo root | ✅ Done (compose validated with `docker compose config`) |
| D5 | Prompt templates with versions | `prompts/` | ✅ Done |
| D6 | RAG evidence | admin UI + `scripts/upload_sample_docs.py` output | ⏳ Needs Azure run |
| D7 | Experiment log + evaluation set | `eval/`, `docs/05-experiments.md` | ⏳ Needs Azure run |
| D8 | Governance note + guardrail test results | `docs/06-governance.md`, pytest | ✅ Done |
| D9 | Presentation & demo | demo script in README | ⏳ Your action |
| — | Git repository with regular commits | — | ⏳ Your action (`git init`, commit per phase) |
| — | Frontend: customer + admin dashboards | `frontend/` (13 customer pages, 8 admin pages incl. login) | ✅ Verified (built; screenshots against live backend) |
