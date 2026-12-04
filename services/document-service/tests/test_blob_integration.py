"""Real Azure Blob Storage round-trip. Skipped unless RUN_AZURE_INTEGRATION=1 and
AZURE_STORAGE_CONNECTION_STRING is set."""
import os
import uuid

import pytest

from app.blob_store import BlobStore

pytestmark = pytest.mark.skipif(os.getenv("RUN_AZURE_INTEGRATION") != "1", reason="RUN_AZURE_INTEGRATION != 1")


async def test_upload_list_delete_real_blob():
    store = BlobStore()
    if not store.configured:
        pytest.skip("AZURE_STORAGE_CONNECTION_STRING not set")
    name = f"it-{uuid.uuid4().hex[:8]}.txt"
    await store.ensure_container()
    url = await store.upload(name, b"hello", "text/plain", {"content_hash": "x"})
    assert name in url
    assert name in [b["name"] for b in await store.list()]
    assert await store.delete(name) is True
