"""Number chat messages within each match, and limit how fast fans post.

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_messages", sa.Column("seq", sa.Integer()))
    op.execute(
        "UPDATE chat_messages SET seq = ("
        "SELECT COUNT(*) FROM chat_messages AS earlier "
        "WHERE earlier.match_id = chat_messages.match_id "
        "AND earlier.id <= chat_messages.id)"
    )
    with op.batch_alter_table("chat_messages") as batch:
        batch.alter_column("seq", existing_type=sa.Integer(), nullable=False)
        batch.create_unique_constraint(
            "unique_chat_sequence", ["match_id", "seq"])

    op.create_table(
        "chat_counters",
        sa.Column("match_id", sa.String(50), sa.ForeignKey("matches.id"),
                  primary_key=True),
        sa.Column("last_seq", sa.Integer(), nullable=False),
    )
    op.execute(
        "INSERT INTO chat_counters (match_id, last_seq) "
        "SELECT match_id, MAX(seq) FROM chat_messages GROUP BY match_id"
    )

    op.create_table(
        "chat_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"),
                  nullable=False),
        sa.Column("at_ms", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_chat_attempts_user_id", "chat_attempts", ["user_id"])


def downgrade() -> None:
    op.drop_table("chat_attempts")
    op.drop_table("chat_counters")
    with op.batch_alter_table("chat_messages") as batch:
        batch.drop_constraint("unique_chat_sequence", type_="unique")
        batch.drop_column("seq")
