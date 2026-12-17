"""Add citas, agenda_franjas, muestras y muestra_eventos (agenda de toma y seguimiento de muestras)

Revision ID: e5b9c3d7f021
Revises: d4a8b2c6e910
Create Date: 2026-12-16 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e5b9c3d7f021'
down_revision: Union[str, None] = 'd4a8b2c6e910'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _creada(nombre: str) -> bool:
    # El arranque del backend ejecuta create_all, que ya pudo haber creado la tabla: la migración es idempotente.
    return sa.inspect(op.get_bind()).has_table(nombre)


def upgrade() -> None:
    if not _creada('agenda_franjas'):
        op.create_table(
            'agenda_franjas',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('dia_semana', sa.Integer(), nullable=False),
            sa.Column('hora_inicio', sa.Time(), nullable=False),
            sa.Column('hora_fin', sa.Time(), nullable=False),
            sa.Column('cupo', sa.Integer(), nullable=False),
            sa.Column('activa', sa.Boolean(), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.UniqueConstraint('dia_semana', 'hora_inicio', name='uq_agenda_franja_dia_hora'),
        )
        op.create_index('ix_agenda_franjas_id', 'agenda_franjas', ['id'])

    if not _creada('citas'):
        op.create_table(
            'citas',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('paciente_id', sa.Integer(), sa.ForeignKey('pacientes.id'), nullable=False),
            sa.Column('fecha', sa.Date(), nullable=False),
            sa.Column('hora', sa.Time(), nullable=True),
            sa.Column('estado', sa.String(), nullable=False),
            sa.Column('sin_cita', sa.Boolean(), nullable=True),
            sa.Column('estudios', sa.Text(), nullable=False),
            sa.Column('id_peticion', sa.String(), nullable=True),
            sa.Column('fecha_consulta', sa.Date(), nullable=True),
            sa.Column('servicio', sa.String(), nullable=True),
            sa.Column('notas', sa.Text(), nullable=True),
            sa.Column('llegada_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('recordatorio_enviado_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('creado_por', sa.Integer(), sa.ForeignKey('usuarios.id'), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index('ix_citas_id', 'citas', ['id'])
        op.create_index('ix_citas_paciente_id', 'citas', ['paciente_id'])
        op.create_index('ix_citas_fecha', 'citas', ['fecha'])
        op.create_index('ix_citas_id_peticion', 'citas', ['id_peticion'])

    if not _creada('muestras'):
        op.create_table(
            'muestras',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('cita_id', sa.Integer(), sa.ForeignKey('citas.id'), nullable=False),
            sa.Column('paciente_id', sa.Integer(), sa.ForeignKey('pacientes.id'), nullable=False),
            sa.Column('codigo', sa.String(), nullable=True),
            sa.Column('tipo', sa.String(), nullable=False),
            sa.Column('estado', sa.String(), nullable=False),
            sa.Column('tomada_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('tomada_por', sa.Integer(), sa.ForeignKey('usuarios.id'), nullable=True),
            sa.Column('recibida_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('recibida_por', sa.Integer(), sa.ForeignKey('usuarios.id'), nullable=True),
            sa.Column('resultado_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('motivo', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
        op.create_index('ix_muestras_id', 'muestras', ['id'])
        op.create_index('ix_muestras_cita_id', 'muestras', ['cita_id'])
        op.create_index('ix_muestras_paciente_id', 'muestras', ['paciente_id'])
        op.create_index('ix_muestras_codigo', 'muestras', ['codigo'], unique=True)

    if not _creada('muestra_eventos'):
        op.create_table(
            'muestra_eventos',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('muestra_id', sa.Integer(), sa.ForeignKey('muestras.id'), nullable=False),
            sa.Column('evento', sa.String(), nullable=False),
            sa.Column('usuario_id', sa.Integer(), sa.ForeignKey('usuarios.id'), nullable=True),
            sa.Column('detalle', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
        op.create_index('ix_muestra_eventos_id', 'muestra_eventos', ['id'])
        op.create_index('ix_muestra_eventos_muestra_id', 'muestra_eventos', ['muestra_id'])


def downgrade() -> None:
    op.drop_table('muestra_eventos')
    op.drop_table('muestras')
    op.drop_table('citas')
    op.drop_table('agenda_franjas')
