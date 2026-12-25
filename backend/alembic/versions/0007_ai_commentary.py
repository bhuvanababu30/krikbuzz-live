"""Add AI commentary jobs, and limit how fast questions are asked.

Revision ID: 0007
Revises: 0006
"""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("matches", sa.Column(
        "last_commentary_seq", sa.Integer(), server_default="0",
        nullable=False))
    op.add_column("balls", sa.Column("commentary_source", sa.String(10)))
    op.add_column("balls", sa.Column("commentary_seq", sa.Integer()))
    # Until now only a scorer could write commentary.
    op.execute("UPDATE balls SET commentary_source = 'scorer' "
               "WHERE commentary IS NOT NULL AND commentary <> ''")
    op.create_index("ix_balls_commentary_seq", "balls",
                    ["match_id", "commentary_seq"], unique=True)

    op.create_table(
        "commentary_jobs",
        sa.Column("ball_id", sa.Integer(), sa.ForeignKey("balls.id"),
                  primary_key=True, autoincrement=False),
        sa.Column("match_id", sa.String(50), sa.ForeignKey("matches.id"),
                  nullable=False),
        sa.Column("created_ms", sa.BigInteger(), nullable=False),
        sa.Column("claimed_until_ms", sa.BigInteger(), nullable=False),
        sa.Column("claim", sa.String(40)),
    )
    op.create_table(
        "question_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"),
                  nullable=False),
        sa.Column("at_ms", sa.BigInteger(), nullable=False),
    )
    op.create_index(
        "ix_question_attempts_user_id", "question_attempts", ["user_id"])


def downgrade() -> None:
    op.drop_table("question_attempts")
    op.drop_table("commentary_jobs")
    op.drop_index("ix_balls_commentary_seq", "balls")
    op.drop_column("balls", "commentary_seq")
    op.drop_column("balls", "commentary_source")
    op.drop_column("matches", "last_commentary_seq")
