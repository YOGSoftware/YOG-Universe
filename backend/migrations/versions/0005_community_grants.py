"""Expiring material-sharing permissions issued by installation administrators."""
import sqlalchemy as sa
from alembic import op

revision = "0005_community_grants"
down_revision = "0004_learning_pathways"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "community_grants",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("label", sa.String(80), nullable=False),
        sa.Column("material_ids", sa.JSON(), nullable=False),
        sa.Column("activity", sa.JSON(), nullable=True),
        sa.Column("expires_at", sa.BigInteger(), nullable=False),
        sa.Column("revoked_at", sa.BigInteger(), nullable=True),
    )
    op.create_index("ix_community_grants_owner_id", "community_grants", ["owner_id"])


def downgrade():
    op.drop_table("community_grants")
