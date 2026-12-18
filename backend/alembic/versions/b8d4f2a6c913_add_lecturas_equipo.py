"""Add lecturas_equipo (bandeja de lecturas en línea del UC-1000)

Revision ID: b8d4f2a6c913
Revises: a7c3e9f1b250
"""
import sqlalchemy as sa
from alembic import op

revision = "b8d4f2a6c913"
down_revision = "a7c3e9f1b250"
branch_labels = None
depends_on = None


def upgrade():
    insp = sa.inspect(op.get_bind())
    if insp.has_table("lecturas_equipo"):
        return
    op.create_table(
        "lecturas_equipo",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("equipo", sa.String(), nullable=False),
        sa.Column("huella", sa.String(64), nullable=False, unique=True),
        sa.Column("id_muestra", sa.String(), nullable=True),
        sa.Column("serie", sa.String(), nullable=True),
        sa.Column("consecutivo", sa.String(), nullable=True),
        sa.Column("codigo", sa.String(), nullable=True),
        sa.Column("tira", sa.String(), nullable=True),
        sa.Column("medido_en", sa.DateTime(), nullable=True),
        sa.Column("resultados", sa.Text(), nullable=True),
        sa.Column("marcas", sa.Integer(), nullable=True, server_default="0"),
        sa.Column("crudo", sa.Text(), nullable=False),
        sa.Column("estado", sa.String(), nullable=False, server_default="pendiente"),
        sa.Column("mensaje", sa.Text(), nullable=True),
        sa.Column("paciente_id", sa.Integer(), sa.ForeignKey("pacientes.id"), nullable=True),
        sa.Column("lote_id", sa.Integer(), sa.ForeignKey("lotes_carga.id"), nullable=True),
        sa.Column("revisado_por", sa.Integer(), sa.ForeignKey("usuarios.id"), nullable=True),
        sa.Column("revisado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recibido_en", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_lecturas_equipo_id", "lecturas_equipo", ["id"])
    op.create_index("ix_lecturas_equipo_id_muestra", "lecturas_equipo", ["id_muestra"])
    op.create_index("ix_lecturas_equipo_estado", "lecturas_equipo", ["estado"])
    op.create_index("ix_lecturas_equipo_paciente_id", "lecturas_equipo", ["paciente_id"])


def downgrade():
    op.drop_table("lecturas_equipo")
