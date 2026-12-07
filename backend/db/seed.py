"""Database seeding for default operator account."""

from __future__ import annotations

import logging
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.security import hash_password
from db.models import AuditEvent, User

logger = logging.getLogger("nightshift.seed")


def ensure_default_user(db: Session) -> None:
    settings = get_settings()
    existing = db.execute(select(User).where(User.username == settings.admin_username)).scalar_one_or_none()
    if existing is not None:
        return

    password = settings.admin_password
    if not password:
        if settings.nightshift_env.lower() == "production":
            raise RuntimeError("NIGHTSHIFT_ADMIN_PASSWORD must be set in production")
        password = secrets.token_urlsafe(14)
        logger.warning(
            "Seeded dev operator '%s' with ephemeral password: %s",
            settings.admin_username,
            password,
        )

    user = User(
        username=settings.admin_username,
        password_hash=hash_password(password),
        role="admin",
    )
    db.add(user)
    db.add(
        AuditEvent(
            actor="system",
            action="user.seeded",
            details_json={"username": settings.admin_username, "role": "admin"},
        )
    )
    db.commit()
