from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    Uuid,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.schema import FetchedValue
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
)


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class UpdatedTimestampMixin(TimestampMixin):
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        server_onupdate=FetchedValue(),
    )


user_roles = Table(
    "user_roles",
    Base.metadata,
    Column(
        "user_id",
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "role_id",
        ForeignKey("roles.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Index("ix_user_roles_role_id", "role_id"),
)


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    roles: Mapped[list[Role]] = relationship(
        secondary=user_roles,
        back_populates="users",
    )
    owned_documents: Mapped[list[Document]] = relationship(back_populates="owner")
    document_acls: Mapped[list[DocumentACL]] = relationship(back_populates="user")
    proposed_previews: Mapped[list[FilingPreview]] = relationship(
        back_populates="proposer",
        foreign_keys="FilingPreview.proposer_id",
    )
    assigned_previews: Mapped[list[FilingPreview]] = relationship(
        back_populates="reviewer",
        foreign_keys="FilingPreview.reviewer_id",
    )
    audit_events: Mapped[list[AuditEvent]] = relationship(back_populates="actor")


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)

    users: Mapped[list[User]] = relationship(
        secondary=user_roles,
        back_populates="roles",
    )
    document_acls: Mapped[list[DocumentRoleACL]] = relationship(
        back_populates="role"
    )


class Document(UpdatedTimestampMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint(
            "logical_document_id",
            "version",
            name="uq_documents_logical_version",
        ),
        UniqueConstraint(
            "source",
            "source_record_id",
            "version",
            name="uq_documents_source_record_version",
        ),
        CheckConstraint(
            "supersedes_document_id IS NULL OR supersedes_document_id <> id",
            name="ck_documents_supersedes_not_self",
        ),
        CheckConstraint(
            "ingestion_status IS NULL OR ingestion_status IN "
            "('success', 'partial', 'failed')",
            name="ck_documents_ingestion_status",
        ),
        CheckConstraint(
            "ingestion_status IS NULL OR "
            "(source IS NOT NULL AND source_record_id IS NOT NULL)",
            name="ck_documents_ingestion_identity",
        ),
        Index("ix_documents_owner_id", "owner_id"),
        Index("ix_documents_document_type", "document_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str | None] = mapped_column(String(100))
    source_record_id: Mapped[str | None] = mapped_column(String(255))
    reference: Mapped[str | None] = mapped_column(String(255))
    family: Mapped[str | None] = mapped_column(String(255))
    language: Mapped[str | None] = mapped_column(String(35))
    status: Mapped[str | None] = mapped_column(String(50))
    date: Mapped[date | None] = mapped_column(Date)
    kind: Mapped[str | None] = mapped_column(String(100))
    logical_document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
        default=uuid4,
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    document_type: Mapped[str] = mapped_column(String(100), nullable=False)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    department: Mapped[str | None] = mapped_column(String(150))
    version: Mapped[str] = mapped_column(String(100), nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(512))
    supersedes_document_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "documents.id",
            ondelete="RESTRICT",
            name="fk_documents_supersedes_document_id_documents",
        )
    )
    closed_by: Mapped[str | None] = mapped_column(String(255))
    due_date: Mapped[date | None] = mapped_column(Date)
    partner: Mapped[str | None] = mapped_column(String(150))
    reply_required: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    replied_by_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "documents.id",
            ondelete="SET NULL",
            name="fk_documents_replied_by_id_documents",
        ),
    )
    file_path: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(String(128))
    ingestion_status: Mapped[str | None] = mapped_column(String(20))
    ingestion_warnings: Mapped[list[Any] | None] = mapped_column(JSON)

    owner: Mapped[User] = relationship(back_populates="owned_documents")
    acls: Mapped[list[DocumentACL]] = relationship(back_populates="document")
    role_acls: Mapped[list[DocumentRoleACL]] = relationship(
        back_populates="document"
    )
    supersedes_document: Mapped[Document | None] = relationship(
        "Document",
        remote_side=lambda: [Document.id],
        foreign_keys=[supersedes_document_id],
        back_populates="superseded_documents",
    )
    superseded_documents: Mapped[list[Document]] = relationship(
        "Document",
        foreign_keys=[supersedes_document_id],
        back_populates="supersedes_document",
    )
    chunks: Mapped[list[Chunk]] = relationship(back_populates="document")
    outgoing_links: Mapped[list[RecordLink]] = relationship(
        back_populates="source_document",
        foreign_keys="RecordLink.source_document_id",
    )
    incoming_links: Mapped[list[RecordLink]] = relationship(
        back_populates="target_document",
        foreign_keys="RecordLink.target_document_id",
    )
    pages: Mapped[list[DocumentPage]] = relationship(back_populates="document")
    filing_previews: Mapped[list[FilingPreview]] = relationship(
        back_populates="document"
    )


class DocumentPage(Base):
    __tablename__ = "document_pages"

    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    page_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    weak_ocr: Mapped[bool] = mapped_column(Boolean, nullable=False)
    ocr_confidence: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )
    ocr_provider: Mapped[str | None] = mapped_column(String(40), nullable=True)

    document: Mapped[Document] = relationship(back_populates="pages")


class DocumentACL(Base):
    __tablename__ = "document_acl"
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "user_id",
            name="uq_document_acl_document_user",
        ),
        CheckConstraint(
            "permission IN ('read', 'write')",
            name="ck_document_acl_permission",
        ),
        Index("ix_document_acl_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id"),
        nullable=False,
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    permission: Mapped[str] = mapped_column(String(10), nullable=False)

    document: Mapped[Document] = relationship(back_populates="acls")
    user: Mapped[User] = relationship(back_populates="document_acls")


class DocumentRoleACL(Base):
    __tablename__ = "document_role_acl"
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "role_id",
            name="uq_document_role_acl_document_role",
        ),
        CheckConstraint(
            "permission IN ('read', 'write')",
            name="ck_document_role_acl_permission",
        ),
        Index("ix_document_role_acl_role_id", "role_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey(
            "documents.id",
            ondelete="RESTRICT",
            name="fk_document_role_acl_document_id_documents",
        ),
        nullable=False,
    )
    role_id: Mapped[int] = mapped_column(
        ForeignKey(
            "roles.id",
            ondelete="RESTRICT",
            name="fk_document_role_acl_role_id_roles",
        ),
        nullable=False,
    )
    permission: Mapped[str] = mapped_column(String(10), nullable=False)

    document: Mapped[Document] = relationship(back_populates="role_acls")
    role: Mapped[Role] = relationship(back_populates="document_acls")


class Chunk(TimestampMixin, Base):
    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "page_number",
            "chunk_index",
            name="uq_chunks_document_page_index",
        ),
        CheckConstraint(
            "embedding IS NOT NULL OR embedding_384 IS NOT NULL",
            name="ck_chunks_has_embedding",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id"),
        nullable=False,
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_search_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalized_search_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(1024),
        nullable=True,
    )
    embedding_model: Mapped[str | None] = mapped_column(String, nullable=True)
    weak_ocr: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    locator: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    embedding_384: Mapped[list[float] | None] = mapped_column(
        Vector(384),
        nullable=True,
    )

    document: Mapped[Document] = relationship(back_populates="chunks")


class RecordLink(TimestampMixin, Base):
    __tablename__ = "record_links"
    __table_args__ = (
        Index("ix_record_links_source_document_id", "source_document_id"),
        Index("ix_record_links_target_document_id", "target_document_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id"),
        nullable=False,
    )
    target_document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id"),
        nullable=False,
    )
    relationship_type: Mapped[str] = mapped_column(String(100), nullable=False)

    source_document: Mapped[Document] = relationship(
        back_populates="outgoing_links",
        foreign_keys=[source_document_id],
    )
    target_document: Mapped[Document] = relationship(
        back_populates="incoming_links",
        foreign_keys=[target_document_id],
    )


class FilingPreview(UpdatedTimestampMixin, Base):
    __tablename__ = "filing_previews"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'withdrawn', 'expired')",
            name="ck_filing_previews_status",
        ),
        Index("ix_filing_previews_document_id", "document_id"),
        Index("ix_filing_previews_proposer_id", "proposer_id"),
        Index("ix_filing_previews_reviewer_status", "reviewer_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id"),
        nullable=False,
    )
    proposer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    revision: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default=text("'pending'"),
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    category: Mapped[str | None] = mapped_column(String(150))
    department: Mapped[str | None] = mapped_column(String(150))
    owner: Mapped[str | None] = mapped_column(String(255))
    folder: Mapped[str | None] = mapped_column(String(1024))
    tags: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        server_default=text("'[]'"),
    )
    guide_citation: Mapped[str | None] = mapped_column(String(255))
    rejection_reason: Mapped[str | None] = mapped_column(Text)

    document: Mapped[Document] = relationship(back_populates="filing_previews")
    proposer: Mapped[User] = relationship(
        back_populates="proposed_previews",
        foreign_keys=[proposer_id],
    )
    reviewer: Mapped[User] = relationship(
        back_populates="assigned_previews",
        foreign_keys=[reviewer_id],
    )


class AuditEvent(TimestampMixin, Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_actor_id", "actor_id"),
        Index("ix_audit_events_resource", "resource_type", "resource_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_id: Mapped[int] = mapped_column(Integer, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
        server_default=text("'{}'"),
    )

    actor: Mapped[User | None] = relationship(back_populates="audit_events")
