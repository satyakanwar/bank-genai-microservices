"""Azure Blob Storage adapter. Azure Blob is the source of truth for RAG documents.

If AZURE_STORAGE_CONNECTION_STRING is missing, every operation raises a clear 503
setup error -- nothing is silently stored on the local filesystem.
"""
from __future__ import annotations

import logging
import os

from azure.core.exceptions import AzureError, ResourceExistsError, ResourceNotFoundError
from azure.storage.blob import ContentSettings
from azure.storage.blob.aio import BlobServiceClient

from app.core.errors import AppError

logger = logging.getLogger("blob")


class BlobStore:
    def __init__(self, connection_string: str | None = None, container: str | None = None) -> None:
        self.connection_string = connection_string or os.getenv("AZURE_STORAGE_CONNECTION_STRING", "")
        self.container = container or os.getenv("AZURE_STORAGE_CONTAINER", "bank-policies")

    @property
    def configured(self) -> bool:
        return bool(self.connection_string) and "<" not in self.connection_string

    def _client(self) -> BlobServiceClient:
        if not self.configured:
            raise AppError(503, "AZURE_STORAGE_NOT_CONFIGURED",
                           "Azure Blob Storage is not configured. Set AZURE_STORAGE_CONNECTION_STRING in .env "
                           "(see README: 'Configure Azure Blob Storage').")
        return BlobServiceClient.from_connection_string(self.connection_string)

    async def ensure_container(self) -> None:
        async with self._client() as svc:
            try:
                await svc.create_container(self.container)
                logger.info("blob container created", extra={"extra_fields": {"container": self.container}})
            except ResourceExistsError:
                pass

    async def upload(self, blob_name: str, data: bytes, content_type: str, metadata: dict[str, str]) -> str:
        try:
            async with self._client() as svc:
                blob = svc.get_blob_client(self.container, blob_name)
                await blob.upload_blob(data, overwrite=True, metadata=metadata,
                                       content_settings=ContentSettings(content_type=content_type))
                return blob.url
        except AppError:
            raise
        except ResourceNotFoundError:
            await self.ensure_container()
            return await self.upload(blob_name, data, content_type, metadata)
        except AzureError as exc:
            logger.error("blob upload failed", extra={"extra_fields": {"error": str(exc)[:300]}})
            raise AppError(502, "BLOB_UPLOAD_FAILED", "Upload to Azure Blob Storage failed")

    async def delete(self, blob_name: str) -> bool:
        try:
            async with self._client() as svc:
                await svc.get_blob_client(self.container, blob_name).delete_blob(delete_snapshots="include")
                return True
        except ResourceNotFoundError:
            return False
        except AppError:
            raise
        except AzureError as exc:
            raise AppError(502, "BLOB_DELETE_FAILED", f"Delete from Azure Blob Storage failed: {str(exc)[:120]}")

    async def list(self) -> list[dict]:
        try:
            async with self._client() as svc:
                container = svc.get_container_client(self.container)
                return [{"name": b.name, "size": b.size, "last_modified": b.last_modified.isoformat(),
                         "content_type": b.content_settings.content_type, "metadata": b.metadata or {}}
                        async for b in container.list_blobs(include=["metadata"])]
        except AppError:
            raise
        except ResourceNotFoundError:
            return []
        except AzureError as exc:
            raise AppError(502, "BLOB_LIST_FAILED", f"Listing Azure Blob Storage failed: {str(exc)[:120]}")


blob_store = BlobStore()
