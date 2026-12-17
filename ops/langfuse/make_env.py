#!/usr/bin/env python3
"""Create ~/.config/langfuse-local/langfuse.env (mode 600): random secrets for every value the official
compose file marks CHANGEME, the image tag, telemetry off, and headless-init values (org, project,
API keys, admin user). Prints variable names only, never values. Refuses to overwrite: a new
ENCRYPTION_KEY or database password would lock Langfuse out of its own data.
Run: python3 -I make_env.py
"""
from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

ENV = Path.home() / ".config" / "langfuse-local" / "langfuse.env"
IMAGE_TAG = "4.99.0"  # langfuse/langfuse and langfuse-worker, released 2026-12-15


def build() -> dict[str, str]:
    pg, minio = secrets.token_hex(24), secrets.token_hex(24)
    return {
        "LANGFUSE_IMAGE_TAG": IMAGE_TAG,
        "TELEMETRY_ENABLED": "false",
        "POSTGRES_PASSWORD": pg,
        "DATABASE_URL": f"postgresql://postgres:{pg}@postgres:5432/postgres",
        "SALT": secrets.token_hex(32),
        "ENCRYPTION_KEY": secrets.token_hex(32),  # 256 bits as 64 hex chars (Langfuse configuration docs)
        "NEXTAUTH_SECRET": secrets.token_hex(32),
        "CLICKHOUSE_PASSWORD": secrets.token_hex(24),
        "REDIS_AUTH": secrets.token_hex(24),
        "MINIO_ROOT_PASSWORD": minio,  # the S3 keys below use MinIO's root user, so they share it
        "LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY": minio,
        "LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY": minio,
        "LANGFUSE_S3_BATCH_EXPORT_SECRET_ACCESS_KEY": minio,
        "LANGFUSE_INIT_ORG_ID": "hermes",
        "LANGFUSE_INIT_ORG_NAME": "Hermes",
        "LANGFUSE_INIT_PROJECT_ID": "hermes",
        "LANGFUSE_INIT_PROJECT_NAME": "Hermes",
        "LANGFUSE_INIT_PROJECT_PUBLIC_KEY": "pk-lf-" + secrets.token_hex(16),
        "LANGFUSE_INIT_PROJECT_SECRET_KEY": "sk-lf-" + secrets.token_hex(24),
        "LANGFUSE_INIT_USER_EMAIL": "admin@hermes.local",
        "LANGFUSE_INIT_USER_NAME": "Admin",
        "LANGFUSE_INIT_USER_PASSWORD": secrets.token_urlsafe(18) + "-7Q",  # letter, digit and symbol guaranteed
    }


def main() -> int:
    if ENV.exists():
        print(f"{ENV} already exists; not overwriting it")
        return 1
    ENV.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    values = build()
    fd = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("# Self-hosted Langfuse secrets (~/dev/hermes/ops/langfuse). Mode 600. Never commit, copy or print.\n")
        f.writelines(f"{k}={v}\n" for k, v in values.items())
    print(f"wrote {ENV} (mode 600) with: {', '.join(values)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
