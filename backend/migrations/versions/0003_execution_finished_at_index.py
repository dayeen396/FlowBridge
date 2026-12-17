"""Add index on executions.finished_at to support retention cleanup."""

from alembic import op

revision = "0003_execution_finished_at_index"
down_revision = "0002_execution_created_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_executions_finished_at "
        "ON executions (finished_at) WHERE finished_at IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_executions_finished_at")
