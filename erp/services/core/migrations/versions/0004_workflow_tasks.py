"""Compatibility marker for the production workflow_tasks schema revision.

The production Core database is already stamped at 0004_workflow_tasks.
The original migration source was omitted from this branch during repository
consolidation. Keep this revision identifier available so Alembic can resolve
the database's recorded version without resetting or restamping production.

The baseline migration creates current SQLAlchemy metadata for fresh installs.
This marker intentionally performs no DDL on an existing database.
"""
revision = "0004_workflow_tasks"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    raise RuntimeError("Compatibility marker is not reversible; do not downgrade production.")
