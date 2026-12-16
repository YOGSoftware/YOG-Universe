"""Shared private learning journeys and public pathway CEG references."""
from alembic import op
import sqlalchemy as sa

revision = "0004_learning_pathways"
down_revision = "0003_mentoring"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("pathway_practice",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("node_id", sa.String(100), primary_key=True),
        sa.Column("app", sa.String(10), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("practice_count", sa.Integer(), nullable=False),
        sa.Column("last_practiced_at", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("practice_count >= 0 AND practice_count <= 100000", name="pathway_practice_count"))
    op.create_table("pathway_plans",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("app", sa.String(10), primary_key=True),
        sa.Column("node_ids", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.BigInteger(), nullable=False))
    op.create_table("pathway_evidence",
        sa.Column("work_id", sa.String(36), sa.ForeignKey("works.id"), primary_key=True),
        sa.Column("node_id", sa.String(100), nullable=False),
        sa.Column("app", sa.String(10), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False))
    op.create_index("ix_pathway_evidence_node_id", "pathway_evidence", ["node_id"])
    op.create_table("pathway_graph_records",
        sa.Column("node_id", sa.String(100), primary_key=True),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("record_hash", sa.String(64), nullable=False),
        sa.Column("claim_id", sa.String(150), nullable=False),
        sa.Column("claim_version", sa.JSON(), nullable=False),
        sa.Column("synced_at", sa.BigInteger(), nullable=False))


def downgrade():
    op.drop_table("pathway_graph_records")
    op.drop_index("ix_pathway_evidence_node_id", table_name="pathway_evidence")
    op.drop_table("pathway_evidence")
    op.drop_table("pathway_plans")
    op.drop_table("pathway_practice")
