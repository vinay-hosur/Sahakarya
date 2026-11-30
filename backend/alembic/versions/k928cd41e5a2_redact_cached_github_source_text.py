"""remove previously cached GitHub README and source excerpts

Revision ID: k928cd41e5a2
Revises: f07de5a31c2e
Create Date: 2026-11-29 12:00:00.000000
"""

from collections.abc import Sequence
import hashlib

import sqlalchemy as sa

from alembic import op

revision: str = "k928cd41e5a2"
down_revision: str = "f07de5a31c2e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REDACTED_TEXT = (
    "README or source-code text was removed by the privacy migration. "
    "Open the linked GitHub source if you have access."
)
REDACTED_ANSWER = (
    "This earlier AI reply used GitHub source or README context removed by the privacy migration. "
    "Ask again using structure-only repository context."
)
SOURCE_TYPES = (
    "github:github_rest_readme",
    "github:github_rest_source_file",
    "github:search_code",
)


def upgrade() -> None:
    context_items = sa.table(
        "context_items",
        sa.column("id", sa.Uuid()),
        sa.column("source_type", sa.String(length=64)),
        sa.column("content_text", sa.Text()),
        sa.column("content_hash", sa.String(length=64)),
        sa.column("metadata_json", sa.JSON()),
    )
    rows = op.get_bind().execute(
        sa.select(
            context_items.c.id,
            context_items.c.source_type,
            context_items.c.metadata_json,
        ).where(context_items.c.source_type.in_(SOURCE_TYPES))
    ).all()
    if not rows:
        return

    content_hash = hashlib.sha256(REDACTED_TEXT.encode("utf-8")).hexdigest()
    identifiers = []
    for row in rows:
        identifiers.append(row.id)
        metadata = dict(row.metadata_json) if isinstance(row.metadata_json, dict) else {}
        metadata["tool_name"] = metadata.get("tool_name") or row.source_type.split(":", 1)[-1]
        metadata["content_retained"] = False
        op.get_bind().execute(
            context_items.update()
            .where(context_items.c.id == row.id)
            .values(
                content_text=REDACTED_TEXT,
                content_hash=content_hash,
                metadata_json=metadata,
            )
        )

    context_embeddings = sa.table(
        "context_embeddings",
        sa.column("context_item_id", sa.Uuid()),
    )
    op.get_bind().execute(
        context_embeddings.delete().where(context_embeddings.c.context_item_id.in_(identifiers))
    )

    request_context = sa.table(
        "request_context",
        sa.column("request_id", sa.Uuid()),
        sa.column("context_item_id", sa.Uuid()),
    )
    request_ids = op.get_bind().scalars(
        sa.select(request_context.c.request_id)
        .distinct()
        .where(request_context.c.context_item_id.in_(identifiers))
    ).all()
    user_requests = sa.table(
        "user_requests",
        sa.column("id", sa.Uuid()),
        sa.column("reasoning_json", sa.JSON()),
    )
    for row in op.get_bind().execute(
        sa.select(user_requests.c.id, user_requests.c.reasoning_json).where(
            user_requests.c.id.in_(request_ids)
        )
    ).all():
        reasoning = row.reasoning_json
        if not isinstance(reasoning, dict):
            continue
        reasoning = {
            **reasoning,
            "answer": REDACTED_ANSWER,
            "citation_ids": [],
            "evidence_assessment": {
                "facts": [],
                "interpretations": [],
                "recommendations": [],
                "unknowns": ["Earlier source text was removed by the privacy migration."],
                "conflicts": [],
            },
            "needs_more_context": True,
            "suggested_action": None,
        }
        op.get_bind().execute(
            user_requests.update()
            .where(user_requests.c.id == row.id)
            .values(reasoning_json=reasoning)
        )

    # Earlier shared assistant replies may also have cited one of these records.
    # Scan saved citation JSON in Python so this remains portable across JSON dialects.
    assistant_messages = sa.table(
        "assistant_messages",
        sa.column("id", sa.Uuid()),
        sa.column("role", sa.String(length=16)),
        sa.column("content", sa.Text()),
        sa.column("citations_json", sa.JSON()),
        sa.column("evidence_json", sa.JSON()),
    )
    affected_ids = {str(identifier).casefold() for identifier in identifiers}
    for row in op.get_bind().execute(
        sa.select(
            assistant_messages.c.id,
            assistant_messages.c.citations_json,
        ).where(assistant_messages.c.role == "assistant")
    ).all():
        citations = row.citations_json
        if not isinstance(citations, list):
            continue
        cited_ids = {
            str(item.get("id")).casefold()
            for item in citations
            if isinstance(item, dict) and item.get("id") is not None
        }
        if not affected_ids.intersection(cited_ids):
            continue
        op.get_bind().execute(
            assistant_messages.update()
            .where(assistant_messages.c.id == row.id)
            .values(
                content=REDACTED_ANSWER,
                citations_json=[],
                evidence_json={
                    "facts": [],
                    "interpretations": [],
                    "recommendations": [],
                    "unknowns": ["Earlier source text was removed by the privacy migration."],
                    "conflicts": [],
                },
            )
        )


def downgrade() -> None:
    # Removed source text and derived embeddings cannot be restored.
    pass
