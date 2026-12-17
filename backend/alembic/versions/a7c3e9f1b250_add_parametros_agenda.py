"""Add agenda_parametros y agenda_cupos_especiales (cupo de autorregistro editable y periodos de campaña)

Revision ID: a7c3e9f1b250
Revises: f2a6d8e1c347
"""
import sqlalchemy as sa
from alembic import op

revision = "a7c3e9f1b250"
down_revision = "f2a6d8e1c347"
branch_labels = None
depends_on = None


def upgrade():
    insp = sa.inspect(op.get_bind())
    if not insp.has_table("agenda_parametros"):
        op.create_table(
            "agenda_parametros",
            sa.Column("clave", sa.String(), primary_key=True),
            sa.Column("valor", sa.String(), nullable=False),
            sa.Column("actualizado_por", sa.Integer(), sa.ForeignKey("usuarios.id"), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
    if not insp.has_table("agenda_cupos_especiales"):
        op.create_table(
            "agenda_cupos_especiales",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("fecha_inicio", sa.Date(), nullable=False),
            sa.Column("fecha_fin", sa.Date(), nullable=False),
            sa.Column("cupo_diario", sa.Integer(), nullable=False),
            sa.Column("motivo", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
        op.create_index("ix_agenda_cupos_especiales_id", "agenda_cupos_especiales", ["id"])
        op.create_index("ix_agenda_cupos_especiales_fecha_inicio", "agenda_cupos_especiales", ["fecha_inicio"])


def downgrade():
    op.drop_table("agenda_cupos_especiales")
    op.drop_table("agenda_parametros")
