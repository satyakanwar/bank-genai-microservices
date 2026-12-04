import io

import pytest
from docx import Document as Docx
from qdrant_client import AsyncQdrantClient

from app.config import Settings
from app.core.database import SessionLocal
from app.llm.azure_client import AzureOpenAIClient
from app.rag.chunker import chunk_pages
from app.rag.extract import extract_pages
from app.rag.ingestion import Ingestor
from app.rag.retriever import retrieve
from app.rag.vector_store import VectorStore
from tests.fakes import DISPUTE, SAVINGS, FakeBlobReader, FakeOpenAI


def cfg(**kw) -> Settings:
    s = Settings()
    s.azure_endpoint, s.azure_api_key, s.azure_api_version = "https://x.openai.azure.com/", "k", "2024-10-21"
    s.chat_deployment, s.embedding_deployment = "chat-dep", "embed-dep"
    s.chunk_size_tokens, s.chunk_overlap_tokens = 40, 8
    for k, v in kw.items():
        setattr(s, k, v)
    return s


@pytest.fixture
def env():
    c = cfg()
    fake = FakeOpenAI()
    llm = AzureOpenAIClient(c, client=fake)
    store = VectorStore(collection="test_col", client=AsyncQdrantClient(location=":memory:"))
    reader = FakeBlobReader({"savings-terms.txt": SAVINGS, "card-dispute.txt": DISPUTE})
    ing = Ingestor(llm, store, reader, SessionLocal, c, notify_document_service=False)
    return c, fake, llm, store, reader, ing


def test_extract_txt_pages_and_docx_page_breaks():
    pages = extract_pages("s.txt", SAVINGS)
    assert [p for p, _ in pages] == [1, 2] and "INR 5,000" in pages[0][1]
    d = Docx()
    d.add_paragraph("Loan eligibility page one.")
    d.add_page_break()
    d.add_paragraph("Documents required page two.")
    buf = io.BytesIO()
    d.save(buf)
    pages = extract_pages("loan.docx", buf.getvalue())
    assert [p for p, _ in pages] == [1, 2] and "page two" in pages[1][1]


def test_extract_pdf_preserves_pages():
    reportlab = pytest.importorskip("reportlab.pdfgen.canvas")
    buf = io.BytesIO()
    c = reportlab.Canvas(buf)
    c.drawString(72, 720, "Fees schedule page one")
    c.showPage()
    c.drawString(72, 720, "Overseas card markup 3.5 percent")
    c.save()
    pages = extract_pages("fees.pdf", buf.getvalue())
    assert [p for p, _ in pages] == [1, 2] and "3.5" in pages[1][1]


def test_chunking_overlap_page_bound_and_stable_ids():
    pages = [(1, " ".join(f"word{i}" for i in range(200))), (2, "short page")]
    a = chunk_pages("d.txt", pages, 50, 10)
    b = chunk_pages("d.txt", pages, 50, 10)
    assert [c.point_id for c in a] == [c.point_id for c in b]  # deterministic
    assert all(c.token_count <= 50 for c in a) and a[-1].page_number == 2
    assert len({c.point_id for c in a}) == len(a)
    with pytest.raises(ValueError):
        chunk_pages("d.txt", pages, 50, 50)


async def test_ingest_creates_vectors_with_metadata(env):
    c, fake, llm, store, reader, ing = env
    report = await ing.ingest()
    assert report.as_dict()["summary"]["INGESTED"] == 2
    pts, _ = await store.client.scroll("test_col", limit=100, with_payload=True)
    payload = pts[0].payload
    for key in ("document_id", "document_name", "blob_path", "page_number", "chunk_id", "chunk_text",
                "upload_date", "content_hash"):
        assert key in payload
    assert payload["blob_path"].startswith("bank-policies/")


async def test_reingestion_unchanged_is_skipped_and_no_duplicates(env):
    c, fake, llm, store, reader, ing = env
    await ing.ingest()
    n1, calls1 = await store.count(), fake.embeddings.calls
    report = await ing.ingest()
    assert report.as_dict()["summary"]["SKIPPED"] == 2
    assert await store.count() == n1 and fake.embeddings.calls == calls1  # no re-embedding
    await ing.ingest(force=True)  # forced re-run upserts the same ids
    assert await store.count() == n1


async def test_changed_document_reingested_and_old_vectors_removed(env):
    c, fake, llm, store, reader, ing = env
    await ing.ingest()
    reader.docs["card-dispute.txt"] = b"Card disputes must now be raised within 45 days of the statement date."
    res = await ing.ingest(["card-dispute.txt"])
    d = res.documents[0]
    assert d.status == "INGESTED" and d.version == 2
    pts, _ = await store.client.scroll("test_col", limit=100, with_payload=True)
    dispute = [p.payload for p in pts if p.payload["document_name"] == "card-dispute.txt"]
    assert len(dispute) == d.chunks and all(p["content_hash"] == d.content_hash for p in dispute)
    assert all("30 days" not in p["chunk_text"] for p in dispute)


async def test_deleted_blob_removes_vectors(env):
    c, fake, llm, store, reader, ing = env
    await ing.ingest()
    del reader.docs["card-dispute.txt"]
    res = await ing.ingest(["card-dispute.txt"])
    assert res.documents[0].status == "REMOVED" and await store.count("card-dispute.txt") == 0


async def test_retrieval_threshold(env):
    c, fake, llm, store, reader, ing = env
    await ing.ingest()
    hit = await retrieve("minimum monthly average balance savings metro", llm, store, top_k=4, threshold=0.3)
    assert hit.found and hit.hits[0]["document_name"] == "savings-terms.txt" and hit.hits[0]["page_number"] == 1
    miss = await retrieve("cricket world cup final score", llm, store, top_k=4, threshold=0.3)
    assert not miss.found
