# 01 — Generative AI use cases for Aria Bank

Assessment topic 5.1 (Introduction to Generative AI).

## Candidate use cases

| # | Use case | Value | Data needed | Risk if wrong | Decision |
|---|---|---|---|---|---|
| 1 | **Policy & product Q&A (RAG)** — customers ask about fees, minimum balance, disputes, loans, privacy | 24×7 answers, fewer branch/call-centre queries, consistent wording of approved policy | Approved policy documents in Azure Blob Storage (`bank-policies`) | Customer acts on a wrong fee/deadline → complaints, regulatory exposure (mis-selling) | **Implemented** with grounding, citations, threshold, "not found" |
| 2 | **Plain-language explanation of the customer's own recent transactions** | Customers understand debits/credits without reading statements; fewer "what is this charge?" calls | The logged-in customer's own ledger entries, fetched through a tool | Mis-described or **another customer's** transaction shown → privacy breach | **Implemented** with function calling and ownership checks |
| 3 | Complaint / dispute triage — classify incoming complaints and draft a case summary for staff | Faster routing, shorter resolution times | Complaint text, transaction metadata | Misrouted complaint, missed regulatory deadline | Not implemented (needs human-in-the-loop case tooling) |
| 4 | Agent assist — suggested replies for call-centre staff, grounded on policy | Shorter handling time, consistent answers | Policy documents, call transcript | Agent forwards a wrong answer | Not implemented (same RAG core could serve it) |
| 5 | Fraud-alert narrative — explain why a transaction was flagged | Better customer communication | Fraud model features | Leaks detection logic; wrong reassurance | Rejected for now: high risk, needs model-risk review |

## Implemented scope

* (a) **Policy and product Q&A via RAG** — `POST /ai/chat`.
* (b) **Explanation of the logged-in customer's recent transactions** — `POST /ai/explain-transactions`
  (also reached from `/ai/chat` when the question is about "my transactions").

## What generative AI must NOT do in this bank

| Not allowed | How it is enforced |
|---|---|
| Execute, initiate or approve transfers, payments, withdrawals, loans or card actions | Scope guardrail refuses action requests; no money-moving tool exists; system prompt forbids it |
| Give investment, tax, legal or personalised financial advice | Scope guardrail (INVESTMENT_ADVICE) + system prompt; disclaimer on every response |
| Reveal another customer's data | Scope guardrail (OTHER_CUSTOMER_DATA); tool scoped to the authenticated user; output redaction of foreign account numbers |
| Answer from outside knowledge or guess policy figures | Similarity threshold (no model call when nothing relevant), "answer only from context", citation validation, "no source → no answer" |
| Reveal its prompts, configuration or secrets | Injection guardrail; system prompt rule; secrets never in prompts |
| Make credit or KYC decisions | Not in scope; decisions stay with bank staff and deterministic systems |

## Users and roles

* **CUSTOMER** — asks policy questions, asks about own transactions.
* **ADMIN** — uploads documents, triggers ingestion, reviews audit logs, token usage, guardrail events and escalations.
* **Bank staff (human escalation)** — receive escalations created for low-confidence answers or explicit requests.
