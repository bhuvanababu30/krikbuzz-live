"""The tables as they were before Alembic was introduced.

A database made by the older app already has these tables, so they are left
exactly as they are. A new, empty database gets them created here.

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = {"users", "matches", "balls", "predictions", "chat_messages"}


def upgrade() -> None:
    existing = TABLES & set(sa.inspect(op.get_bind()).get_table_names())
    if existing == TABLES:
        return
    if existing:
        raise RuntimeError(
            f"Only some tables exist ({sorted(existing)}). "
            "Check this database by hand before migrating it."
        )

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_users_id", "users", ["id"])
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "matches",
        sa.Column("id", sa.String(50), primary_key=True),
        sa.Column("team1", sa.String(100), nullable=False),
        sa.Column("team2", sa.String(100), nullable=False),
        sa.Column("status", sa.String(30)),
        sa.Column("current_innings", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True)),
    )

    op.create_table(
        "balls",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("match_id", sa.String(50), sa.ForeignKey("matches.id"),
                  nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("innings", sa.Integer(), nullable=False),
        sa.Column("over_number", sa.Integer(), nullable=False),
        sa.Column("ball_in_over", sa.Integer(), nullable=False),
        sa.Column("batter", sa.String(100)),
        sa.Column("bowler", sa.String(100)),
        sa.Column("runs_batter", sa.Integer()),
        sa.Column("extras", sa.Integer()),
        sa.Column("extra_type", sa.String(20)),
        sa.Column("total_runs", sa.Integer()),
        sa.Column("is_legal", sa.Boolean()),
        sa.Column("is_wicket", sa.Boolean()),
        sa.Column("dismissal", sa.String(100)),
        sa.Column("commentary", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("match_id", "seq", name="unique_match_sequence"),
    )
    op.create_index("ix_balls_id", "balls", ["id"])

    op.create_table(
        "predictions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("match_id", sa.String(50), sa.ForeignKey("matches.id"),
                  nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"),
                  nullable=False),
        sa.Column("innings", sa.Integer(), nullable=False),
        sa.Column("over", sa.Integer(), nullable=False),
        sa.Column("bucket", sa.String(10), nullable=False),
        sa.Column("points", sa.Integer()),
        sa.Column("scored", sa.Boolean()),
        sa.Column("created_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("match_id", "user_id", "innings", "over",
                            name="unique_user_prediction_per_over"),
    )
    op.create_index("ix_predictions_id", "predictions", ["id"])

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("match_id", sa.String(50), sa.ForeignKey("matches.id"),
                  nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"),
                  nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_chat_messages_id", "chat_messages", ["id"])


def downgrade() -> None:
    raise RuntimeError(
        "Refusing to downgrade past the baseline: it would delete all data."
    )
