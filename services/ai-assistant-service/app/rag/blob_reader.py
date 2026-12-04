"""Reads source documents from Azure Blob Storage (the only document source for RAG)."""
from __future__ import annotations

from dataclasses import dataclass

from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob.aio import BlobServiceClient

from app.config import settings


class BlobNotConfiguredError(Exception):
    pass


@dataclass
class BlobDocument:
    name: str
    data: bytes
    last_modified: str
    metadata: dict


class BlobReader:
    def __init__(self, connection_string: str | None = None, container: str | None = None):
        self.connection_string = connection_string or settings.storage_connection_string
        self.container = container or settings.storage_container

    def _svc(self) -> BlobServiceClient:
        if not self.connection_string or "<" in self.connection_string:
            raise BlobNotConfiguredError("AZURE_STORAGE_CONNECTION_STRING is not configured")
        return BlobServiceClient.from_connection_string(self.connection_string)

    async def list_names(self) -> list[str]:
        async with self._svc() as svc:
            try:
                return [b.name async for b in svc.get_container_client(self.container).list_blobs()
                        if b.name.lower().endswith((".pdf", ".docx", ".txt"))]
            except ResourceNotFoundError:
                return []

    async def read(self, name: str) -> BlobDocument | None:
        async with self._svc() as svc:
            blob = svc.get_blob_client(self.container, name)
            try:
                props = await blob.get_blob_properties()
                data = await (await blob.download_blob()).readall()
            except ResourceNotFoundError:
                return None
            return BlobDocument(name=name, data=data, last_modified=props.last_modified.isoformat(),
                                metadata=props.metadata or {})
