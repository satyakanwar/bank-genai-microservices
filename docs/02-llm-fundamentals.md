# 02 — LLM fundamentals applied in this system

Assessment topic 5.2.

## Tokens, context window, hallucination and grounding (short note)

**Tokens.** A model reads and writes text as tokens — pieces of words (roughly 3–4 English characters each on
average). Cost, latency and limits are all measured in tokens: *prompt tokens* (system prompt + instructions +
retrieved context + question) and *completion tokens* (the answer). Our service counts tokens locally with `tiktoken`
(`cl100k_base`) only for planning (chunk sizes, context budget); the **authoritative counts come from the `usage`
field of every Azure OpenAI response**, which we store per call.

**Context window.** The maximum number of tokens (prompt + completion) a model can process in one call. It depends on
the deployed model (for example, GPT-4o-family models support 128K tokens; check the model card of your deployment).
A large window does not mean we should fill it: more context costs more, is slower, and can dilute relevance. We
therefore cap retrieved context at `MAX_CONTEXT_TOKENS=3500` and output at `MAX_OUTPUT_TOKENS=500`.

**Hallucination.** LLMs generate plausible text from patterns, not facts from a database. Asked about "the minimum
balance", a model with no context will produce a confident, typical-sounding figure that may be wrong for *this* bank.

**Why grounding is needed in a bank.** Fees, deadlines and eligibility rules are contractual and regulated. A wrong
number is a mis-selling or complaint risk. Grounding (RAG) forces answers to come from approved documents, lets us
show citations the customer can verify, and lets us *refuse* when the documents do not contain the answer. Experiment
E5 measures this: RAG vs model-only, counting figures not supported by the documents.

## How the code applies these concepts

| Concept | Implementation | Where |
|---|---|---|
| Prompt / completion / total tokens per call | Read from `response.usage`; stored in `ai_model_calls` and summed into `ai_audit_logs`; returned to the client in `usage` | `app/llm/azure_client.py`, `app/governance.py` |
| Token visibility | Chat UI shows tokens per answer; admin "Token usage" page; `GET /ai/admin/usage` | frontend `Assistant.jsx`, `TokenUsage.jsx` |
| Input size limit | `MAX_INPUT_CHARS=2000` → **reject** with `422 INPUT_TOO_LONG` (we reject rather than truncate so a question is never silently changed); request logged | `assistant._preflight` |
| Context budget | Retrieved blocks added best-first until `MAX_CONTEXT_TOKENS` | `rag/retriever.build_context` |
| Temperature | `TEMPERATURE=0.2` for policy Q&A (factual, repeatable); `EXPLAIN_TEMPERATURE=0.3` for explanations (slightly more natural wording, facts still come from the tool); `0.0` for JSON repair | `.env`, `config.py` |
| top_p | `TOP_P=1.0` (we tune temperature, not both at once) | `.env` |
| max_tokens | `MAX_OUTPUT_TOKENS=500` — enough for a 150-word answer + JSON wrapper; caps cost and rambling | `.env` |
| Timeouts & retries | `AZURE_OPENAI_TIMEOUT_SECONDS=30`, 4 retries, exponential back-off with jitter, honours `Retry-After` on 429 | `azure_client._with_retries` |
| Content filter | 400 `content_filter` or `finish_reason=content_filter` → safe `FILTERED` response + guardrail event | `azure_client`, `assistant._llm_error` |

## Cost estimation per 1,000 questions

`GET /ai/admin/usage` computes, from stored token logs:

```
cost_per_1000 = 1000 × ( Σ chat_prompt_tokens × P_in + Σ chat_completion_tokens × P_out
                         + Σ query_embedding_tokens × P_emb ) / 1,000,000 / number_of_questions
```

`P_in`, `P_out`, `P_emb` are **USD per 1M tokens for your deployed models and region**, taken from the official
Azure OpenAI pricing page and set in `.env` (`AZURE_OPENAI_PRICE_INPUT_PER_1M`, `..._OUTPUT_PER_1M`,
`..._EMBEDDING_PER_1M`). The repository deliberately ships **no price values**: prices differ by model, region and
deployment type and change over time. Until they are set the endpoint reports `PRICING_NOT_CONFIGURED`.

Record your figures here after running the evaluation set:

| Item | Value (fill from `/ai/admin/usage`) |
|---|---|
| Chat deployment / model | |
| Embedding deployment / model | |
| Prices used (in / out / embedding, per 1M) and date checked | |
| Avg prompt tokens per question | |
| Avg completion tokens per question | |
| Cost per 1,000 questions | |

**How token logs inform design (viva):** refusals, injection blocks and "not found" answers cost **zero chat tokens**
because guardrails and the similarity threshold run before the model. Prompt tokens dominate cost in RAG (context
blocks + few-shot examples), so top-k and few-shot length are the main cost levers — E4 compares accuracy vs tokens
for top-k 2/4/8, and E1 shows what the few-shot examples cost in tokens.

## Model limitations we design around

* Knowledge is frozen at training time and does not include this bank's documents → RAG.
* Non-determinism even at low temperature → low temperature + JSON schema validation + E2 consistency measurement.
* Self-reported confidence is not calibrated → we show it separately from the *measured* retrieval similarity and use both for escalation.
* Prompt injection cannot be fully prevented by prompting alone → layered guardrails (see 06-governance).
* Arithmetic and long tables are error-prone → amounts are computed by the banking services, never by the model.
