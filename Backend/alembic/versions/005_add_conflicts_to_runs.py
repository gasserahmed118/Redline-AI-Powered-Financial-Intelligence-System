from alembic import op
import sqlalchemy as sa

revision = "005_add_conflicts_to_runs"
down_revision = "004_add_timeline_to_runs"
branch_labels = None
depends_on = None

def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.add_column("runs", sa.Column("conflicts", sa.Integer(), nullable=False, server_default="0"))
    else:
        # SQLite: add column with default
        op.add_column("runs", sa.Column("conflicts", sa.Integer(), nullable=False, server_default="0"))

def downgrade():
    op.drop_column("runs", "conflicts")