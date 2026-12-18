"""Add archivo_sha256 a lotes_carga (cargas del Excel del Vitros por correo sin duplicar)

Revision ID: c3e7a1d5f820
Revises: b8d4f2a6c913
"""
import sqlalchemy as sa
from alembic import op

revision = "c3e7a1d5f820"
down_revision = "b8d4f2a6c913"
branch_labels = None
depends_on = None


def upgrade():
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("lotes_carga")}
    if "archivo_sha256" not in cols:
        op.add_column("lotes_carga", sa.Column("archivo_sha256", sa.String(64), nullable=True))
        op.create_index("ix_lotes_carga_archivo_sha256", "lotes_carga", ["archivo_sha256"])


def downgrade():
    op.drop_index("ix_lotes_carga_archivo_sha256", table_name="lotes_carga")
    op.drop_column("lotes_carga", "archivo_sha256")
