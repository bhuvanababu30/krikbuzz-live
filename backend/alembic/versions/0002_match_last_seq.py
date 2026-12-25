"""Give each match a counter for allocating ball sequence numbers.

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("matches", sa.Column(
        "last_seq", sa.Integer(), nullable=False, server_default="0"
    ))
    # Existing matches carry on from their newest ball.
    op.execute(
        "UPDATE matches SET last_seq = COALESCE("
        "(SELECT MAX(seq) FROM balls WHERE balls.match_id = matches.id), 0)"
    )


def downgrade() -> None:
    op.drop_column("matches", "last_seq")
