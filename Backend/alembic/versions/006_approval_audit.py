from alembic import op
import sqlalchemy as sa

revision = "006_approval_audit"
down_revision = "005_add_conflicts_to_runs"
branch_labels = None
depends_on = None

def upgrade():
    bind = op.get_bind()
    op.create_table(
        "approval_audits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("action_id", sa.Integer(), sa.ForeignKey("actions.id", ondelete="CASCADE"), index=True, nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(255), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("payload_snapshot", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("evidence_snapshot_hash", sa.String(64), nullable=True),
        sa.Column("report_hash", sa.String(64), nullable=True),
        sa.Column("policy_version", sa.String(32), nullable=False),
        sa.Column("previous_event_id", sa.Integer(), sa.ForeignKey("approval_audits.id"), nullable=True),
    )
    # SQLite automatically creates indexes for foreign keys, so we don't need explicit create_index
    if bind.dialect.name == "postgresql":
        op.create_index("ix_approval_audits_action_id", "approval_audits", ["action_id"])
        op.create_index("ix_approval_audits_previous_event_id", "approval_audits", ["previous_event_id"])

def downgrade():
    op.drop_table("approval_audits")