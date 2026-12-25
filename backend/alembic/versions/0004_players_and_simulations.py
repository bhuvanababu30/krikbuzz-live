"""Add line-ups, who was at the crease, free hits and simulations.

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("balls", sa.Column("non_striker", sa.String(100)))
    op.add_column("balls", sa.Column("dismissed_player", sa.String(100)))
    op.add_column("balls", sa.Column(
        "free_hit", sa.Boolean(), nullable=False, server_default=sa.false()
    ))
    # Only the striker can be out in these ways. Old run outs stay unknown,
    # because the older app did not record who was out.
    op.execute(
        "UPDATE balls SET dismissed_player = batter "
        "WHERE is_wicket AND dismissal IS NOT NULL "
        "AND LOWER(REPLACE(dismissal, '_', ' ')) "
        "NOT IN ('run out', 'obstructing the field')"
    )

    op.create_table(
        "match_players",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("match_id", sa.String(50), sa.ForeignKey("matches.id"),
                  nullable=False),
        sa.Column("team", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("is_bowler", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("match_id", "team", "position",
                            name="unique_player_position"),
        sa.UniqueConstraint("match_id", "team", "name",
                            name="unique_player_name"),
    )

    op.create_table(
        "simulations",
        sa.Column("match_id", sa.String(50), sa.ForeignKey("matches.id"),
                  primary_key=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("interval_ms", sa.Integer(), nullable=False),
        sa.Column("balls_left", sa.Integer()),
        sa.Column("owner", sa.String(40)),
        sa.Column("lease_until_ms", sa.BigInteger(), nullable=False),
        sa.Column("error", sa.String(300)),
    )


def downgrade() -> None:
    op.drop_table("simulations")
    op.drop_table("match_players")
    op.drop_column("balls", "free_hit")
    op.drop_column("balls", "dismissed_player")
    op.drop_column("balls", "non_striker")
