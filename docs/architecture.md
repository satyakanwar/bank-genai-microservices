# Architecture — Aria Bank: AI-Enabled Retail Banking on Microservices

Deliverable D2. Covers the service diagram, data ownership, event flow, AI flow, key design decisions and the
viva questions from the assessment.

## 1. System overview

```mermaid
flowchart LR
  subgraph Client
    UI[React SPA<br/>nginx :3000]
    PM[Postman]
  end
  UI -- /api/* --> GW
  PM --> GW
  GW[api-gateway :8000<br/>JWT check · RBAC · rate limit · correlation ID · routing]
  GW -- validate token --> AUTH
  GW --> AUTH[auth-service]
  GW --> CUS[customer-service]
  GW --> ACC[account-service]
  GW --> TXN[transaction-service]
  GW --> NOT[notification-service]
  GW --> DOC[document-service]
  GW --> AI[ai-assistant-service]

  AUTH --- ADB[(auth_db)]
  CUS --- CDB[(customer_db)]
  ACC --- ACDB[(account_db)]
  TXN --- TDB[(transaction_db)]
  NOT --- NDB[(notification_db)]
  DOC --- DDB[(document_db<br/>metadata)]
  AI --- AIDB[(ai_db<br/>audit · usage · guardrails)]

  ACC -- REST: profile check --> CUS
  TXN -- REST: ownership + atomic movement --> ACC
  AI -- REST: own accounts --> ACC
  AI -- REST: recent txns (user-scoped) --> TXN
  DOC -- REST: trigger ingest / remove --> AI
  AI -- REST: ingestion status --> DOC

  TXN -- outbox --> MQ{{RabbitMQ<br/>bank.events}}
  AUTH -- outbox --> MQ
  MQ --> NOT

  DOC -- upload/delete --> BLOB[(Azure Blob Storage<br/>container bank-policies)]
  AI -- read blobs --> BLOB
  AI -- vectors --> QD[(Qdrant)]
  AI -- chat + embeddings --> AOAI[Azure OpenAI]
```

| Service | Responsibility | Data store (owned exclusively) | Talks to |
|---|---|---|---|
| api-gateway | Single entry point: routing, JWT validation (via auth-service `/auth/validate`, 30 s cache), role rules, per-user/IP rate limiting, login brute-force limit, correlation IDs, strips spoofable headers, hides `/internal/*` | none | all services |
| auth-service | Registration, login, bcrypt hashing, JWT (HS256, `jti`), logout = jti denylist, CUSTOMER/ADMIN, admin seeded from env, `user.login` event | `auth_db`: users, revoked_tokens, outbox_events | RabbitMQ |
| customer-service | Profile CRUD, validation (age ≥ 18, Indian mobile, PIN), KYC status (ADMIN) | `customer_db`: customers | — |
| account-service | Open SAVINGS/CURRENT accounts (12-digit Luhn number, zero balance), balances, **atomic idempotent balance movements** | `account_db`: accounts, balance_movements | customer-service |
| transaction-service | Deposit, withdraw, transfer (requestId), immutable ledger, statements with running balance, history, summary | `transaction_db`: transactions, ledger_entries (append-only trigger), outbox_events | account-service, RabbitMQ |
| notification-service | Consumes events, stores notifications idempotently, retry ×3 with back-off, DLQ | `notification_db`: notifications, failed_events | RabbitMQ |
| document-service | ADMIN upload/list/get/delete of PDF/DOCX/TXT, validation (extension, MIME, magic bytes, size), versioning by SHA-256, triggers ingestion | **Azure Blob** `bank-policies` + `document_db` metadata | Azure Blob, ai-assistant |
| ai-assistant-service | RAG ingestion & query, Azure OpenAI chat/embeddings, function calling, prompts, guardrails, audit, token usage, rate limit, escalation | Qdrant collection `bank_policies` + `ai_db` | Azure OpenAI, Azure Blob, Qdrant, account, transaction, document |

Every service exposes `GET /health` (DB/Qdrant readiness → 200 or 503), returns errors as
`{"error": {"code", "message", "details", "correlation_id"}}`, logs JSON lines that include the correlation ID, and
publishes OpenAPI docs at `/docs` (exported to `docs/openapi/*.json`).

## 2. Data ownership

* **Seven PostgreSQL containers** (one per service that needs a relational store), each with its own user and password.
  No service has credentials for another service's database; cross-service data is obtained **only through REST APIs**.
* Money is `NUMERIC(18,2)` in the DB and `Decimal` in Python — never floats. `CHECK (balance >= 0)` and `CHECK (amount > 0)` constraints back up application checks.
* Schemas are created by **Alembic migrations** that run on container start (`alembic upgrade head`).

| Database | Tables | Notable constraints |
|---|---|---|
| auth_db | users, revoked_tokens, outbox_events | unique email, role check |
| customer_db | customers | unique user_id, KYC status check |
| account_db | accounts, balance_movements | unique account_number, balance ≥ 0, **unique idempotency_key** |
| transaction_db | transactions, ledger_entries, outbox_events | **unique request_id**, ledger UPDATE/DELETE blocked by trigger |
| notification_db | notifications, failed_events | unique (event_id, user_id) → idempotent consumption |
| document_db | documents | unique name, content_hash, version |
| ai_db | ai_audit_logs, ai_model_calls, ai_guardrail_events, ai_escalations, ai_chat_messages, ai_ingested_documents | unique document_name in ingestion registry |

**Why each service owns its database (viva):** independent deployability and schema evolution, failure isolation,
and enforced boundaries. If two services shared a DB, a schema change in one could break the other, one service
could bypass the other's business rules (e.g. write balances without the overdraft check), and they could no longer be
scaled, backed up or secured independently.

## 3. Money movement: atomic and idempotent transfers

Balances belong to account-service; the ledger belongs to transaction-service. A transfer is a small saga keyed by the
client's `requestId`:

```mermaid
sequenceDiagram
  participant C as Client
  participant G as Gateway
  participant T as transaction-service
  participant A as account-service
  participant Q as RabbitMQ
  participant N as notification-service
  C->>G: POST /transactions/transfer {requestId, source, dest, amount}
  G->>T: forward (JWT, X-Correlation-ID)
  T->>T: requestId exists? COMPLETED → return stored result (replayed=true)
  T->>A: GET /internal/accounts/{source} (ownership check → 403)
  T->>A: GET /internal/accounts/by-number/{dest} (validate destination)
  T->>T: INSERT transaction PENDING (unique request_id)
  T->>A: POST /internal/accounts/movements {idempotency_key=requestId}
  A->>A: BEGIN; SELECT … FOR UPDATE (ids ascending); check funds;<br/>debit + credit + movement row; COMMIT
  A-->>T: balances after
  T->>T: one local tx: 2 ledger entries + outbox event + status COMPLETED
  T-->>C: 201 Created
  T--)Q: outbox relay publishes transaction.transfer.completed
  Q--)N: consume → notifications for sender and receiver
```

* **Atomicity:** both balance updates happen inside a single database transaction in account-service, so they
  commit or roll back together.
* **Idempotency at two levels:** `transactions.request_id` is unique (stops duplicate sagas, including concurrent
  ones), and `balance_movements.idempotency_key` is unique (account-service ignores a replayed movement).
  Replaying the same `requestId` returns the stored result; reusing it with a different payload returns `409`.
* **Concurrency:** rows are locked with `SELECT … FOR UPDATE` in ascending id order, which prevents lost updates and
  deadlocks between opposite transfers. Verified live: 20 parallel withdrawals of ₹400 from ₹6,000 → exactly 15
  succeeded and the balance ended at ₹0; 5 concurrent identical transfers → one debit.
* **Failure handling:** a business rejection (insufficient funds) marks the transaction FAILED. A timeout leaves it
  PENDING; the client retries with the same `requestId` and the saga resumes safely because the movement is idempotent.

## 4. Event flow (RabbitMQ)

* Exchange `bank.events` (topic, durable). Routing keys: `transaction.deposit.completed`,
  `transaction.withdrawal.completed`, `transaction.transfer.completed`, `user.login`.
* **Transactional outbox:** the event row is written in the same DB transaction as the business change; a background
  relay publishes it with publisher confirms. The HTTP request never waits for the broker or the consumer, and no event
  is lost if RabbitMQ is down — it is published when the broker returns.
* notification-service queue `notification-service.events` (durable) with `x-dead-letter-exchange = bank.events.dlx`
  → `notification-service.dlq`. A failing message is republished with `x-retry-count+1` after exponential back-off
  (2 s, 4 s, 8 s); after 3 retries it is rejected, dead-lettered and copied to `failed_events`.
* Consumption is idempotent: unique `(event_id, user_id)`.
* **If notification-service is down (viva):** transfers still succeed; events wait in the durable queue and are
  processed when it restarts. If RabbitMQ itself is down, events wait in the outbox table.

## 5. AI flows

### 5.1 Ingestion (Blob → Qdrant)

```mermaid
flowchart LR
  A[ADMIN uploads PDF/DOCX/TXT] --> D[document-service<br/>validate · SHA-256 · version]
  D --> B[(Azure Blob<br/>bank-policies)]
  D -- POST /internal/ingest --> I[ai-assistant ingestion]
  I -- download --> B
  I --> X[extract text per page<br/>pypdf · python-docx · TXT form-feeds]
  X --> C[token chunks 600/80<br/>never cross a page]
  C --> E[Azure OpenAI embeddings<br/>batches of 16]
  E --> Q[(Qdrant upsert<br/>deterministic point ids)]
  Q --> R[delete vectors with old content_hash]
  R --> S[registry + status → document-service]
```

Payload per vector: `document_id, document_name, blob_path, page_number, chunk_id, chunk_index, chunk_text,
upload_date, content_hash, version, token_count, ingested_at, chunk_size_tokens, chunk_overlap_tokens`.
Unchanged documents (same hash and chunking, vectors present) are **SKIPPED** with no embedding cost.

### 5.2 Query: `POST /ai/chat`

```mermaid
flowchart TD
  Q[question] --> RL{per-user rate limit}
  RL -- exceeded --> R429[429 + audit]
  RL --> LEN{> MAX_INPUT_CHARS?}
  LEN -- yes --> R422[422 + audit]
  LEN --> PII[mask card · Aadhaar · phone · email · PAN]
  PII --> INJ{injection rules}
  INJ -- hit --> BLK[BLOCKED + guardrail event]
  INJ --> SC{scope / intent}
  SC -- action · other customer · advice · off-topic --> REF[REFUSED, versioned message, 0 tokens]
  SC -- human --> ESC[ESCALATED + escalation record]
  SC -- my transactions --> TOOL[function-calling flow]
  SC -- policy --> EMB[embed question]
  EMB --> TOPK[Qdrant top-k]
  TOPK --> TH{any score ≥ threshold?}
  TH -- no --> NF[NOT_FOUND — chat model NOT called]
  TH -- yes --> P[system_prompt@1.0.0 + policy_qa@1.0.0<br/>context blocks S1..Sk]
  P --> LLM[Azure OpenAI chat · JSON mode]
  LLM --> V{Pydantic schema valid?}
  V -- no, twice --> ERR[ERROR, safe message]
  V --> CIT{citations ⊆ retrieved chunks?}
  CIT -- none valid --> NF2[NOT_FOUND: no source, no answer]
  CIT --> OUT[redact output · confidence · disclaimer]
  OUT --> AUD[(audit log + token usage)]
```

### 5.3 Transaction explanation (function calling)

1. The model receives the list of the caller's own account ids (masked numbers) and one tool,
   `get_recent_transactions(account_id, limit≤10)`.
2. The model **requests** the tool. The service — not the model — validates: known tool name, JSON arguments,
   account owned by the authenticated user (account-service), then queries transaction-service with the
   **authenticated user id** (double scoping). Unknown tools and foreign accounts are denied and logged.
3. Minimal, masked data is returned as the tool result; the model writes the plain-language explanation.
4. There is no tool that moves money, so the LLM can never execute or approve transactions.

**Function calling vs. putting data in the prompt (viva):** with tools, the service decides what data is fetched,
for whom, and how much — authorisation happens in code, after the model's request, and every call is auditable.
Pasting data into the prompt means pre-selecting data before knowing what is needed (more tokens, more exposure) and
relying on the model not to misuse it. Tool calling is safer because the model never holds credentials or query power.

## 6. Security model

* JWT HS256 with `sub, role, email, jti, exp`; gateway validates via auth-service (revocation-aware), and every
  service re-verifies the signature (defence in depth if the gateway is bypassed on the internal network).
* RBAC at two layers: gateway role rules + per-endpoint dependencies (`require_admin`, `require_customer`).
* Internal endpoints (`/internal/*`) require `X-Internal-Token` and are never routed by the gateway; the gateway strips
  client-supplied `X-Internal-Token`, `X-User-*` and correlation headers.
* Ownership checks return `403` (B7); the AI tool returns the same message for "not found" and "not yours".
* Secrets only via `.env` (git-ignored); `.env.example` holds placeholders; `scripts/generate_secrets.py` creates strong local values.
* Containers run as a non-root user; only the gateway and frontend are exposed publicly (other ports bind to 127.0.0.1 for Swagger/demo).

## 7. Moving from Docker Compose to a managed environment (viva)

| Concern | Compose (now) | Managed (e.g. AKS / Azure Container Apps) |
|---|---|---|
| Secrets | `.env` file | Azure Key Vault + managed identity (no keys for OpenAI/Blob at all) |
| Databases | 7 Postgres containers | Azure Database for PostgreSQL Flexible Server, one DB/server per service, private endpoints |
| Messaging | RabbitMQ container | Azure Service Bus (or managed RabbitMQ) |
| Vector DB | Qdrant container | Qdrant Cloud / Azure AI Search |
| Scaling | single replicas | HPA on CPU/RPS; rate limiter and token cache move to Redis |
| Ingress | gateway container | Azure API Management / Application Gateway + WAF |
| Monitoring | JSON logs | OpenTelemetry traces (correlation ID → trace ID), Azure Monitor, alerts on 5xx, DLQ depth, token spend |

## 8. Known limitations

* In-memory rate limiters and token cache assume one gateway / AI replica (documented; Redis for scale-out).
* Rule-based injection and scope classifiers are explainable but can be evaded by paraphrase (see governance note).
* DOCX has no fixed pagination; pages are derived from explicit/rendered page breaks.
