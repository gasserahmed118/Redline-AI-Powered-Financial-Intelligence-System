from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
try:
    from pgvector.sqlalchemy import Vector
except Exception:
    Vector = None
revision="001_initial"
down_revision=None
branch_labels=None
depends_on=None

def _json_type(bind):
    if bind.dialect.name == "postgresql":
        return postgresql.JSONB(astext_type=sa.Text())
    return sa.JSON()
def upgrade():
    bind=op.get_bind()
    jsonb = _json_type(bind)
    if bind.dialect.name=="postgresql": op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table("companies",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("ticker",sa.String(16),nullable=False),sa.Column("cik",sa.String(16),nullable=False),sa.Column("name",sa.String(255),nullable=False),sa.Column("sector",sa.String(128)))
    op.create_index("ix_companies_ticker","companies",["ticker"],unique=True); op.create_index("ix_companies_cik","companies",["cik"],unique=True)
    op.create_table("watchlist_items",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("company_id",sa.Integer(),sa.ForeignKey("companies.id",ondelete="CASCADE")),sa.Column("active",sa.Boolean(),default=True),sa.Column("notes",sa.Text()))
    op.create_table("documents",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("source_type",sa.String(32)),sa.Column("external_id",sa.String(128)),sa.Column("url",sa.Text()),sa.Column("title",sa.Text()),sa.Column("form_type",sa.String(32)),sa.Column("filing_date",sa.Date()),sa.Column("content_hash",sa.String(64)),sa.Column("raw_path",sa.Text()),sa.Column("metadata",jsonb))
    op.create_table("document_sections",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("document_id",sa.Integer(),sa.ForeignKey("documents.id",ondelete="CASCADE")),sa.Column("heading",sa.Text()),sa.Column("item_code",sa.String(32)),sa.Column("text",sa.Text()),sa.Column("char_start",sa.Integer()),sa.Column("char_end",sa.Integer()),sa.Column("page_no",sa.Integer()),sa.Column("bbox",jsonb),sa.Column("dom_anchor",sa.Text()))
    emb_type=Vector(384) if Vector and bind.dialect.name=="postgresql" else jsonb
    tsv_type=postgresql.TSVECTOR() if bind.dialect.name=="postgresql" else sa.Text()
    op.create_table("chunks",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("document_id",sa.Integer(),sa.ForeignKey("documents.id",ondelete="CASCADE")),sa.Column("section_id",sa.Integer(),sa.ForeignKey("document_sections.id",ondelete="SET NULL")),sa.Column("text",sa.Text()),sa.Column("embedding",emb_type),sa.Column("tsv",tsv_type),sa.Column("metadata",jsonb),sa.Column("content_hash",sa.String(64)))
    op.create_table("runs",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("status",sa.String(32)),sa.Column("watchlist_snapshot",jsonb),sa.Column("brief_text",sa.Text()),sa.Column("plan",jsonb),sa.Column("mode",sa.String(32)),sa.Column("model_resolved",sa.String(255)),sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now()),sa.Column("updated_at",sa.DateTime(timezone=True),server_default=sa.func.now()),sa.Column("error",sa.Text()))
    op.create_table("step_attempts",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("run_id",sa.Integer(),sa.ForeignKey("runs.id",ondelete="CASCADE")),sa.Column("step_name",sa.String(128)),sa.Column("attempt",sa.Integer()),sa.Column("status",sa.String(32)),sa.Column("input_hash",sa.String(64)),sa.Column("output",jsonb),sa.Column("error",sa.Text()),sa.Column("started_at",sa.DateTime(timezone=True),server_default=sa.func.now()),sa.Column("finished_at",sa.DateTime(timezone=True)))
    op.create_table("events",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("run_id",sa.Integer(),sa.ForeignKey("runs.id",ondelete="CASCADE")),sa.Column("event_type",sa.String(128)),sa.Column("payload",jsonb),sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now()))
    op.create_table("findings",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("run_id",sa.Integer(),sa.ForeignKey("runs.id",ondelete="CASCADE")),sa.Column("analyst_id",sa.String(128)),sa.Column("claim",sa.Text()),sa.Column("materiality",sa.String(64)),sa.Column("citations",jsonb),sa.Column("numbers",jsonb),sa.Column("tainted",sa.Boolean()),sa.Column("raw",jsonb))
    op.create_table("briefing_claims",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("run_id",sa.Integer(),sa.ForeignKey("runs.id",ondelete="CASCADE")),sa.Column("text",sa.Text()),sa.Column("citations",jsonb),sa.Column("numeric_state",sa.String(64)),sa.Column("critic_status",sa.String(64)))
    op.create_table("actions",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("run_id",sa.Integer(),sa.ForeignKey("runs.id",ondelete="CASCADE")),sa.Column("action_type",sa.String(32)),sa.Column("payload",jsonb),sa.Column("rendered_bytes",sa.Text()),sa.Column("status",sa.String(32)),sa.Column("idempotency_key",sa.String(128),unique=True),sa.Column("policy_decision",sa.String(64)),sa.Column("approver",sa.String(255)),sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now()),sa.Column("executed_at",sa.DateTime(timezone=True)))
    op.create_table("contacts",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("email",sa.String(255),unique=True),sa.Column("name",sa.String(255)),sa.Column("allowlisted",sa.Boolean()))
    op.create_table("llm_cache",sa.Column("request_hash",sa.String(64),primary_key=True),sa.Column("response",jsonb),sa.Column("model",sa.String(255)),sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now()))
    op.create_table("costs",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("run_id",sa.Integer(),sa.ForeignKey("runs.id",ondelete="CASCADE")),sa.Column("step",sa.String(128)),sa.Column("model",sa.String(255)),sa.Column("tokens_in",sa.Integer()),sa.Column("tokens_out",sa.Integer()),sa.Column("cost_usd",sa.Numeric(10,6),server_default="0"))
def downgrade():
    for table in ["costs","llm_cache","contacts","actions","briefing_claims","findings","events","step_attempts","runs","chunks","document_sections","documents","watchlist_items","companies"]:
        op.drop_table(table)
