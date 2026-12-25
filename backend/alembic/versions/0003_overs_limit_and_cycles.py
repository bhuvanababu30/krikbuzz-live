"""Add overs limits, and cycle numbers for matches that are replayed.

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

PREDICTION_RULE = "unique_user_prediction_per_over"


def _cycle_column():
    return sa.Column("cycle", sa.Integer(), nullable=False, server_default="1")


def upgrade() -> None:
    op.add_column("matches", sa.Column(
        "overs_limit", sa.Integer(), nullable=False, server_default="20"
    ))
    op.add_column("matches", _cycle_column())

    op.add_column("balls", _cycle_column())
    op.create_index(
        "ix_balls_match_cycle_innings", "balls",
        ["match_id", "cycle", "innings"]
    )

    # On SQLite this copies the rows into a new table with the new rule.
    with op.batch_alter_table("predictions") as batch:
        batch.add_column(_cycle_column())
        batch.drop_constraint(PREDICTION_RULE, type_="unique")
        batch.create_unique_constraint(
            PREDICTION_RULE,
            ["match_id", "user_id", "cycle", "innings", "over"]
        )


def downgrade() -> None:
    replayed = op.get_bind().execute(
        sa.text("SELECT COUNT(*) FROM matches WHERE cycle > 1")
    ).scalar()
    if replayed:
        raise RuntimeError(
            "Refusing to downgrade: scores from different cycles would mix."
        )

    with op.batch_alter_table("predictions") as batch:
        batch.drop_constraint(PREDICTION_RULE, type_="unique")
        batch.create_unique_constraint(
            PREDICTION_RULE, ["match_id", "user_id", "innings", "over"]
        )
        batch.drop_column("cycle")

    op.drop_index("ix_balls_match_cycle_innings", "balls")
    op.drop_column("balls", "cycle")
    op.drop_column("matches", "cycle")
    op.drop_column("matches", "overs_limit")
