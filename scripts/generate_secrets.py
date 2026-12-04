#!/usr/bin/env python3
"""Create .env from .env.example, filling every local secret (JWT, internal token, DB and
RabbitMQ passwords, admin password) with strong random values. Azure values are left as
placeholders for you to paste in. Refuses to overwrite an existing .env."""
import re
import secrets
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
src, dst = root / ".env.example", root / ".env"
if dst.exists():
    sys.exit(".env already exists - not overwriting.")

LOCAL = {"JWT_SECRET": 48, "INTERNAL_SERVICE_TOKEN": 32, "ADMIN_PASSWORD": 12, "RABBITMQ_PASSWORD": 20}
out = []
for line in src.read_text().splitlines():
    m = re.match(r"^([A-Z0-9_]+)=(.*)$", line)
    if m and (m.group(1) in LOCAL or m.group(1).endswith("_DB_PASSWORD")):
        n = LOCAL.get(m.group(1), 20)
        val = secrets.token_urlsafe(n)[:n]
        if m.group(1) == "ADMIN_PASSWORD":
            val = "Adm1n" + val  # satisfies letter+digit policy
        out.append(f"{m.group(1)}={val}")
    else:
        out.append(line)
dst.write_text("\n".join(out) + "\n")
print(f"Created {dst}. Now paste your Azure OpenAI and Blob Storage values into it.")
print("Admin login:", next(l for l in out if l.startswith("ADMIN_EMAIL")), "/ see ADMIN_PASSWORD in .env")
