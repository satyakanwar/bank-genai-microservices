# 04 — RAG design: Azure Blob Storage + Azure OpenAI embeddings + Qdrant

Assessment topic 5.4.

## Components

| Concern | Choice | Reason |
|---|---|---|
| Document store | Azure Blob Storage, container `bank-policies` (mandatory) | Source of truth; documents are never stored only on local disk |
| Text extraction | `pypdf` (per page), `python-docx` (page breaks + tables), UTF-8 TXT (form-feed or `=== Page N ===` markers) | Preserves page numbers for citations |
| Chunking | Token-based (tiktoken `cl100k_base`), `CHUNK_SIZE_TOKENS=600`, `CHUNK_OVERLAP_TOKENS=80`, **never crossing a page** | Every chunk has exactly one page number; overlap keeps clause boundaries intact |
| Embeddings | Azure OpenAI embedding deployment, batches of 16 | Mandatory provider; batching cuts round-trips |
| Vector DB | Qdrant (container), cosine distance, payload indexes on `document_name`, `content_hash`, `page_number` | Local, fast, metadata filters for deletes |
| Retrieval | Top-k (`TOP_K=4`) then similarity threshold (`SIMILARITY_THRESHOLD`) | Threshold decides "not found" before any chat call |
| Generation | `system_prompt@1.0.0` + `policy_qa@1.0.0`, JSON mode, temperature 0.2 | Grounded, validated, cited |

## Ingestion pipeline

1. ADMIN uploads through document-service (`POST /documents`): extension + MIME + magic-byte + size checks, safe
   file name, SHA-256 content hash. Same hash as the current version → `UNCHANGED` (no new blob, no re-ingest).
   Different content → blob overwritten, `version+1`.
2. document-service calls `POST /internal/ingest` on ai-assistant-service (or the ADMIN calls `POST /ai/ingest`, which
   lists the container and processes **every blob**, including blobs added directly in the Azure portal).
3. Each blob is downloaded, hashed, extracted per page, chunked, embedded and upserted.
4. Vectors of older versions (different `content_hash`) are deleted; if the chunking configuration changed, the
   document's old vectors are removed first.
5. The registry `ai_ingested_documents` records hash, version, pages, chunks, chunk config and embedding tokens;
   document-service shows `INGESTED / SKIPPED / FAILED` with chunk counts. Deleting a document removes its blob and vectors.

Structured ingestion log lines (evidence D6):

```json
{"message": "document ingested", "document": "savings-account-terms.pdf", "pages": 3, "chunks": 3, "version": 1, "embedding_tokens": "<from Azure usage>", "content_hash": "<sha256 prefix>"}
{"message": "document unchanged, skipped", "document": "fees-and-charges-schedule.pdf", "chunks": 2}
{"message": "ingestion run complete", "INGESTED": 0, "SKIPPED": 5, "FAILED": 0, "REMOVED": 0, "total_points": 14}
```
Field names are exact. Page and chunk counts are what the extractor/chunker produce for the sample documents at
600/80 (verified locally: 14 chunks across the 5 documents); embedding tokens and hashes appear only in a real Azure
run — capture it with `docker compose logs ai-assistant-service | grep -i ingest`.

### Duplicate prevention — how and why it works

| Mechanism | Effect |
|---|---|
| Content hash per document | Unchanged blobs are skipped without spending embedding tokens |
| Deterministic point id = uuid5(document, chunk size, overlap, page, chunk index, chunk-text hash) | Re-running ingestion **upserts the same ids** — duplicates are impossible |
| Delete-where `document_name = X AND content_hash ≠ new` | Removes outdated chunks of a changed document |
| Registry chunk count compared with Qdrant count | A partially failed run is detected and re-ingested |

Tests: `test_reingestion_unchanged_is_skipped_and_no_duplicates`, `test_changed_document_reingested_and_old_vectors_removed`,
`test_deleted_blob_removes_vectors`.

## Query pipeline

1. Authenticate; guardrails (rate limit, size, PII masking, injection, scope).
2. Embed the **masked** question.
3. Qdrant top-k by cosine similarity; keep hits with `score ≥ SIMILARITY_THRESHOLD`.
4. **No hit passes → return "I could not find this information in the bank's documents." without calling the chat
   model** (status `NOT_FOUND`, zero chat tokens, retrieval scores logged).
5. Build numbered context blocks `[S1] document: … | page: …` within `MAX_CONTEXT_TOKENS`.
6. Chat completion (JSON) → Pydantic validation → citation validation against retrieved chunks.
7. Response: `answer`, `sources[{document, page, chunk_id, score, blob_path}]`, `confidence{retrieval_top_score,
   model_self_reported, threshold, level}`, `usage`, `prompt_versions`, `disclaimer`.

**What happens when retrieval returns nothing relevant, and why (viva):** the system answers "not found" and does not
call the model, because an LLM asked without evidence will produce a plausible guess — exactly the failure that is
unacceptable for fees and deadlines. It is also cheaper and is logged for content-gap analysis.

## Choosing chunk size, overlap, top-k and threshold

Starting values come from the assessment (600/80, k=4, 0.75) and are tuned with experiments E0, E3 and E4
(`docs/05-experiments.md`). Two notes from building the system:

* Because chunks are page-bounded, any chunk size larger than the longest page behaves identically. With the sample
  documents (longest page ≈ 530 tokens) 600 and 1000 produce the same 14 chunks, while 300 splits pages into 20 chunks.
  Smaller chunks make retrieval more precise but can separate a rule from its exceptions — E3 measures the trade-off.
* **Cosine-similarity scales differ between embedding models.** Newer embedding models often give relevant passages
  similarities well below 0.75. If every question returns NOT_FOUND, run E0 (threshold calibration) — it records the
  top score of every answerable and unanswerable question and suggests the cut that best separates them.
