#!/usr/bin/env python3
"""Upload the sample bank documents to Azure Blob Storage through the API gateway (as ADMIN),
run ingestion, and print the vector-index statistics (evidence for D6).

    python scripts/upload_sample_docs.py                      # the 5 core documents
    python scripts/upload_sample_docs.py --demo-new-document  # demo step 5: the locker policy
Reads ADMIN_EMAIL / ADMIN_PASSWORD from the environment or from .env.
"""
import argparse
import json
import mimetypes
import os
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def env(name: str) -> str | None:
    if os.getenv(name):
        return os.environ[name]
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if line.startswith(f"{name}="):
                return line.split("=", 1)[1].strip()
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gateway", default=os.getenv("GATEWAY_URL", "http://localhost:8000"))
    ap.add_argument("--demo-new-document", action="store_true")
    args = ap.parse_args()
    c = httpx.Client(base_url=args.gateway, timeout=300)
    r = c.post("/auth/login", json={"email": env("ADMIN_EMAIL"), "password": env("ADMIN_PASSWORD")})
    r.raise_for_status()
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    folder = ROOT / "sample-docs" / ("demo-new-document" if args.demo_new_document else "")
    files = sorted(p for p in folder.glob("*.*") if p.suffix.lower() in (".pdf", ".docx", ".txt"))
    names = []
    for p in files:
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        r = c.post("/documents?ingest=false", headers=h, files={"file": (p.name, p.read_bytes(), ctype)})
        if r.status_code >= 400:
            raise SystemExit(f"Upload of {p.name} failed: {r.text}")
        d = r.json()
        names.append(d["document"]["name"])
        print(f"uploaded {p.name:45} -> blob bank-policies/{d['document']['blob_path']}  ({d['action']}, v{d['document']['version']})")

    print("\nRunning ingestion (Blob -> extract -> chunk -> embed -> Qdrant)...")
    r = c.post("/ai/ingest", headers=h, json={"document_names": names})
    if r.status_code >= 400:
        raise SystemExit(f"Ingestion failed: {r.text}")
    rep = r.json()
    for d in rep["documents"]:
        print(f"  {d['status']:9} {d['document_name']:45} pages={d['pages']} chunks={d['chunks']} {d['message']}")
    print(f"Summary: {rep['summary']}  total vectors={rep['total_points']}  ({rep['duration_ms']} ms)")

    stats = c.get("/ai/admin/vector-stats", headers=h).json()
    print("\nQdrant collection:", json.dumps({k: stats[k] for k in ('collection', 'points', 'vector_size', 'documents')}, indent=2))


if __name__ == "__main__":
    main()
