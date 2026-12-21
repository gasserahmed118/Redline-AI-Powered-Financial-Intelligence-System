from alembic import op
import sqlalchemy as sa

revision = "002_add_idempotency_key"
down_revision = "001_initial"
branch_labels = None
depends_on = None

def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.add_column("runs", sa.Column("idempotency_key", sa.String(128), nullable=True))
        op.create_unique_constraint("uq_runs_idempotency_key", "runs", ["idempotency_key"])
        op.create_index("ix_runs_idempotency_key", "runs", ["idempotency_key"])
    else:
        # SQLite: add column and create unique index
        op.add_column("runs", sa.Column("idempotency_key", sa.String(128), nullable=True))
        op.create_index("uq_runs_idempotency_key", "runs", ["idempotency_key"], unique=True)

def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_constraint("uq_runs_idempotency_key", "runs", type_="unique")
        op.drop_index("ix_runs_idempotency_key", "runs")
        op.drop_column("runs", "idempotency_key")
    else:
        op.drop_index("uq_runs_idempotency_key", "runs")
        op.drop_column("runs", "idempotency_key")