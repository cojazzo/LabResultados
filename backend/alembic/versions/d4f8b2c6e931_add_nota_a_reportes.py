"""Add nota a reportes_generados (nota del laboratorio en el PDF)

Revision ID: d4f8b2c6e931
Revises: c3e7a1d5f820
"""
import sqlalchemy as sa
from alembic import op

revision = "d4f8b2c6e931"
down_revision = "c3e7a1d5f820"
branch_labels = None
depends_on = None


def upgrade():
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("reportes_generados")}
    if "nota" not in cols:
        op.add_column("reportes_generados", sa.Column("nota", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("reportes_generados", "nota")
