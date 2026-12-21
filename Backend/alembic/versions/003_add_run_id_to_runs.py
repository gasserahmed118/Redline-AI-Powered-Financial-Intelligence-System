from alembic import op
import sqlalchemy as sa

revision = "003_add_run_id_to_runs"
down_revision = "002_add_idempotency_key"
branch_labels = None
depends_on = None

def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.add_column("runs", sa.Column("run_id", sa.String(32), nullable=True))
        op.create_unique_constraint("uq_runs_run_id", "runs", ["run_id"])
        op.create_index("ix_runs_run_id", "runs", ["run_id"])
    else:
        # SQLite: add column and create unique index
        op.add_column("runs", sa.Column("run_id", sa.String(32), nullable=True))
        op.create_index("uq_runs_run_id", "runs", ["run_id"], unique=True)

def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_constraint("uq_runs_run_id", "runs", type_="unique")
        op.drop_index("ix_runs_run_id", "runs")
        op.drop_column("runs", "run_id")
    else:
        op.drop_index("uq_runs_run_id", "runs")
        op.drop_column("runs", "run_id")