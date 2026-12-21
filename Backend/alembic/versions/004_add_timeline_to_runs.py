from alembic import op
import sqlalchemy as sa

revision = "004_add_timeline_to_runs"
down_revision = "003_add_run_id_to_runs"
branch_labels = None
depends_on = None

def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.add_column("runs", sa.Column("timeline", sa.JSON(), nullable=False, server_default="[]"))
    else:
        # SQLite: add column with default
        op.add_column("runs", sa.Column("timeline", sa.JSON(), nullable=False, server_default="[]"))

def downgrade():
    op.drop_column("runs", "timeline")