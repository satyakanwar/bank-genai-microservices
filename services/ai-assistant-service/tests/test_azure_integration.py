"""Integration tests against REAL Azure OpenAI / Blob Storage.

Skipped unless RUN_AZURE_INTEGRATION=1 and the Azure variables are set, e.g.:
    set -a; source ../../.env; set +a; RUN_AZURE_INTEGRATION=1 pytest tests/test_azure_integration.py -v
"""
import os
import uuid

import pytest

from app.config import Settings
from app.llm.azure_client import AzureOpenAIClient

pytestmark = pytest.mark.skipif(os.getenv("RUN_AZURE_INTEGRATION") != "1", reason="RUN_AZURE_INTEGRATION != 1")


@pytest.fixture
def live_cfg():
    s = Settings()
    if not s.azure_openai_configured:
        pytest.skip("Azure OpenAI variables not configured")
    return s


async def test_real_chat_returns_usage(live_cfg):
    llm = AzureOpenAIClient(live_cfg)
    res = await llm.chat([{"role": "user", "content": "Reply with the single word: ok"}], purpose="integration",
                         max_tokens=5, temperature=0)
    assert res.usage.prompt_tokens > 0 and res.usage.total_tokens >= res.usage.prompt_tokens
    assert res.content


async def test_real_embedding_dimensions(live_cfg):
    res = await AzureOpenAIClient(live_cfg).embed(["minimum balance savings account"], purpose="integration")
    assert len(res.vectors) == 1 and len(res.vectors[0]) >= 256 and res.usage.total_tokens > 0


async def test_real_blob_roundtrip(live_cfg):
    if not live_cfg.blob_configured:
        pytest.skip("Blob not configured")
    from azure.storage.blob.aio import BlobServiceClient
    from app.rag.blob_reader import BlobReader
    name = f"integration-test-{uuid.uuid4().hex[:8]}.txt"
    async with BlobServiceClient.from_connection_string(live_cfg.storage_connection_string) as svc:
        blob = svc.get_blob_client(live_cfg.storage_container, name)
        await blob.upload_blob(b"integration test", overwrite=True)
        try:
            doc = await BlobReader().read(name)
            assert doc and doc.data == b"integration test"
        finally:
            await blob.delete_blob()
