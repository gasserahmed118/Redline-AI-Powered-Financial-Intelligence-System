from datetime import date, datetime
from typing import Any
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func, text, JSON
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db import Base
try:
    from pgvector.sqlalchemy import Vector
except Exception:
    Vector = None  # type: ignore
JSONType = JSONB().with_variant(JSON, "sqlite")
VectorType = Vector(384) if Vector is not None else JSONB
TSVectorType = TSVECTOR().with_variant(Text, "sqlite")
class Company(Base):
    __tablename__="companies"
    id:Mapped[int]=mapped_column(primary_key=True)
    ticker:Mapped[str]=mapped_column(String(16),unique=True,index=True)
    cik:Mapped[str]=mapped_column(String(16),unique=True,index=True)
    name:Mapped[str]=mapped_column(String(255))
    sector:Mapped[str|None]=mapped_column(String(128))
    watchlist_items:Mapped[list["WatchlistItem"]]=relationship(back_populates="company")
class WatchlistItem(Base):
    __tablename__="watchlist_items"
    id:Mapped[int]=mapped_column(primary_key=True)
    company_id:Mapped[int]=mapped_column(ForeignKey("companies.id",ondelete="CASCADE"),index=True)
    active:Mapped[bool]=mapped_column(Boolean,default=True)
    notes:Mapped[str|None]=mapped_column(Text)
    company:Mapped[Company]=relationship(back_populates="watchlist_items")
class Document(Base):
    __tablename__="documents"
    id:Mapped[int]=mapped_column(primary_key=True)
    source_type:Mapped[str]=mapped_column(String(32),index=True)
    external_id:Mapped[str|None]=mapped_column(String(128),index=True)
    url:Mapped[str|None]=mapped_column(Text)
    title:Mapped[str|None]=mapped_column(Text)
    form_type:Mapped[str|None]=mapped_column(String(32),index=True)
    filing_date:Mapped[date|None]=mapped_column(Date,index=True)
    content_hash:Mapped[str]=mapped_column(String(64),index=True)
    raw_path:Mapped[str|None]=mapped_column(Text)
    meta:Mapped[dict[str,Any]]=mapped_column("metadata",JSONType,default=dict)
    sections:Mapped[list["DocumentSection"]]=relationship(back_populates="document")
class DocumentSection(Base):
    __tablename__="document_sections"
    id:Mapped[int]=mapped_column(primary_key=True)
    document_id:Mapped[int]=mapped_column(ForeignKey("documents.id",ondelete="CASCADE"),index=True)
    heading:Mapped[str|None]=mapped_column(Text)
    item_code:Mapped[str|None]=mapped_column(String(32),index=True)
    text:Mapped[str]=mapped_column(Text)
    char_start:Mapped[int]=mapped_column(Integer)
    char_end:Mapped[int]=mapped_column(Integer)
    page_no:Mapped[int|None]=mapped_column(Integer)
    bbox:Mapped[dict[str,Any]|None]=mapped_column(JSONType)
    dom_anchor:Mapped[str|None]=mapped_column(Text)
    document:Mapped[Document]=relationship(back_populates="sections")
class Chunk(Base):
    __tablename__="chunks"
    id:Mapped[int]=mapped_column(primary_key=True)
    document_id:Mapped[int]=mapped_column(ForeignKey("documents.id",ondelete="CASCADE"),index=True)
    section_id:Mapped[int|None]=mapped_column(ForeignKey("document_sections.id",ondelete="SET NULL"),index=True)
    text:Mapped[str]=mapped_column(Text)
    embedding:Mapped[Any|None]=mapped_column(VectorType,nullable=True)
    tsv:Mapped[Any|None]=mapped_column(TSVectorType,nullable=True)
    meta:Mapped[dict[str,Any]]=mapped_column("metadata",JSONType,default=dict)
    content_hash:Mapped[str]=mapped_column(String(64),index=True)
class Run(Base):
    __tablename__="runs"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_runs_idempotency_key"), UniqueConstraint("run_id", name="uq_runs_run_id"))
    id:Mapped[int]=mapped_column(primary_key=True)
    run_id:Mapped[str]=mapped_column(String(32), unique=True, index=True)
    status:Mapped[str]=mapped_column(String(32),default="queued",index=True)
    watchlist_snapshot:Mapped[dict[str,Any]]=mapped_column(JSONType,default=dict)
    brief_text:Mapped[str|None]=mapped_column(Text)
    plan:Mapped[dict[str,Any]|None]=mapped_column(JSONType)
    timeline:Mapped[list[dict[str,Any]]]=mapped_column(JSONType,default=list)
    mode:Mapped[str|None]=mapped_column(String(32))
    model_resolved:Mapped[str|None]=mapped_column(String(255))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now(),onupdate=func.now())
    error:Mapped[str|None]=mapped_column(Text)
    idempotency_key:Mapped[str|None]=mapped_column(String(128), unique=True, index=True)
    conflicts:Mapped[int]=mapped_column(Integer, default=0)
class StepAttempt(Base):
    __tablename__="step_attempts"
    id:Mapped[int]=mapped_column(primary_key=True)
    run_id:Mapped[int]=mapped_column(ForeignKey("runs.id",ondelete="CASCADE"),index=True)
    step_name:Mapped[str]=mapped_column(String(128),index=True)
    attempt:Mapped[int]=mapped_column(Integer,default=1)
    status:Mapped[str]=mapped_column(String(32),default="running")
    input_hash:Mapped[str|None]=mapped_column(String(64))
    output:Mapped[dict[str,Any]|None]=mapped_column(JSONType)
    error:Mapped[str|None]=mapped_column(Text)
    started_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    finished_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
class Event(Base):
    __tablename__="events"
    id:Mapped[int]=mapped_column(primary_key=True)
    run_id:Mapped[int]=mapped_column(ForeignKey("runs.id",ondelete="CASCADE"),index=True)
    event_type:Mapped[str]=mapped_column(String(128),index=True)
    payload:Mapped[dict[str,Any]]=mapped_column(JSONType,default=dict)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
class Finding(Base):
    __tablename__="findings"
    id:Mapped[int]=mapped_column(primary_key=True)
    run_id:Mapped[int]=mapped_column(ForeignKey("runs.id",ondelete="CASCADE"),index=True)
    analyst_id:Mapped[str]=mapped_column(String(128))
    claim:Mapped[str]=mapped_column(Text)
    materiality:Mapped[str|None]=mapped_column(String(64))
    citations:Mapped[list[dict[str,Any]]]=mapped_column(JSONType,default=list)
    numbers:Mapped[dict[str,Any]]=mapped_column(JSONType,default=dict)
    tainted:Mapped[bool]=mapped_column(Boolean,default=False)
    raw:Mapped[dict[str,Any]]=mapped_column(JSONType,default=dict)
class BriefingClaim(Base):
    __tablename__="briefing_claims"
    id:Mapped[int]=mapped_column(primary_key=True)
    run_id:Mapped[int]=mapped_column(ForeignKey("runs.id",ondelete="CASCADE"),index=True)
    text:Mapped[str]=mapped_column(Text)
    citations:Mapped[list[dict[str,Any]]]=mapped_column(JSONType,default=list)
    numeric_state:Mapped[str]=mapped_column(String(64),default="unverified")
    critic_status:Mapped[str]=mapped_column(String(64),default="pending")
class Action(Base):
    __tablename__="actions"
    __table_args__=(UniqueConstraint("idempotency_key",name="uq_actions_idempotency_key"),)
    id:Mapped[int]=mapped_column(primary_key=True)
    run_id:Mapped[int]=mapped_column(ForeignKey("runs.id",ondelete="CASCADE"),index=True)
    action_type:Mapped[str]=mapped_column(String(32))
    payload:Mapped[dict[str,Any]]=mapped_column(JSONType,default=dict)
    rendered_bytes:Mapped[str|None]=mapped_column(Text)
    status:Mapped[str]=mapped_column(String(32),default="pending",index=True)
    idempotency_key:Mapped[str]=mapped_column(String(128))
    policy_decision:Mapped[str|None]=mapped_column(String(64))
    approver:Mapped[str|None]=mapped_column(String(255))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    executed_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
class ApprovalAudit(Base):
    __tablename__="approval_audits"
    id:Mapped[int]=mapped_column(primary_key=True)
    action_id:Mapped[int]=mapped_column(ForeignKey("actions.id",ondelete="CASCADE"),index=True)
    event_type:Mapped[str]=mapped_column(String(64))  # created, approved, rejected, conflicts_resolved, invalidated, reapproved
    actor:Mapped[str]=mapped_column(String(255))
    timestamp:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    payload_snapshot:Mapped[dict[str,Any]]=mapped_column(JSONType,default=dict)  # Full snapshot of approval state at this point
    evidence_snapshot_hash:Mapped[str|None]=mapped_column(String(64))  # Hash of evidence snapshot at time of event
    report_hash:Mapped[str|None]=mapped_column(String(64))  # Hash of rendered report at time of event
    policy_version:Mapped[str]=mapped_column(String(32))
    previous_event_id:Mapped[int|None]=mapped_column(ForeignKey("approval_audits.id"), nullable=True)
class Contact(Base):
    __tablename__="contacts"
    id:Mapped[int]=mapped_column(primary_key=True)
    email:Mapped[str]=mapped_column(String(255),unique=True,index=True)
    name:Mapped[str|None]=mapped_column(String(255))
    allowlisted:Mapped[bool]=mapped_column(Boolean,default=False)
class LLMCache(Base):
    __tablename__="llm_cache"
    request_hash:Mapped[str]=mapped_column(String(64),primary_key=True)
    response:Mapped[dict[str,Any]]=mapped_column(JSONType)
    model:Mapped[str]=mapped_column(String(255))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
class Cost(Base):
    __tablename__="costs"
    id:Mapped[int]=mapped_column(primary_key=True)
    run_id:Mapped[int|None]=mapped_column(ForeignKey("runs.id",ondelete="CASCADE"),index=True)
    step:Mapped[str]=mapped_column(String(128))
    model:Mapped[str]=mapped_column(String(255))
    tokens_in:Mapped[int]=mapped_column(Integer,default=0)
    tokens_out:Mapped[int]=mapped_column(Integer,default=0)
    cost_usd:Mapped[float]=mapped_column(Numeric(10,6),default=0,server_default=text("0"))
