"""Singletons shared by the routers (built once per process)."""
from __future__ import annotations

from functools import lru_cache

from app.assistant import Assistant
from app.config import settings
from app.core.database import SessionLocal
from app.governance import make_recorder
from app.llm.azure_client import AzureOpenAIClient
from app.rag.blob_reader import BlobReader
from app.rag.ingestion import Ingestor
from app.rag.vector_store import VectorStore


@lru_cache(maxsize=1)
def vector_store() -> VectorStore:
    return VectorStore()


@lru_cache(maxsize=1)
def assistant() -> Assistant:
    return Assistant(vector_store(), SessionLocal, settings)


def ingestor() -> Ingestor:
    llm = assistant().llm_for(None)
    llm.recorder = make_recorder(SessionLocal, None)
    return Ingestor(llm, vector_store(), BlobReader(), SessionLocal, settings)
