"""Tenant-scoped SQLAlchemy repository helper."""

from typing import Generic, Type, TypeVar
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.interfaces import DatabaseRepository


ModelT = TypeVar("ModelT")


class TenantScopedRepository(DatabaseRepository[ModelT], Generic[ModelT]):
    """Generic repository enforcing organisation_id scoping on tenant-owned models."""

    def __init__(self, model: Type[ModelT]) -> None:
        self._model = model

    def get_by_id(
        self,
        session: Session,
        record_id: UUID,
        organisation_id: UUID | None,
    ) -> ModelT | None:
        stmt = select(self._model).where(self._model.id == record_id)  # type: ignore[attr-defined]
        if organisation_id is not None:
            stmt = stmt.where(self._model.organisation_id == organisation_id)  # type: ignore[attr-defined]
        return session.execute(stmt).scalar_one_or_none()

    def list_scoped(
        self,
        session: Session,
        organisation_id: UUID | None,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ModelT]:
        stmt = select(self._model)
        if organisation_id is not None:
            stmt = stmt.where(self._model.organisation_id == organisation_id)  # type: ignore[attr-defined]
        stmt = stmt.offset(offset).limit(limit)
        return list(session.execute(stmt).scalars().all())

    def save(self, session: Session, entity: ModelT) -> ModelT:
        session.add(entity)
        session.flush()
        session.refresh(entity)
        return entity
