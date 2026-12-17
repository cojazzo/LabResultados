"""Add preregistros (autorregistro público) y citas.canal

Revision ID: f2a6d8e1c347
Revises: e5b9c3d7f021
Create Date: 2026-12-17 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f2a6d8e1c347'
down_revision: Union[str, None] = 'e5b9c3d7f021'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # El arranque del backend ejecuta create_all (crea tablas, no columnas): la migración es idempotente.
    insp = sa.inspect(op.get_bind())
    if 'canal' not in {c['name'] for c in insp.get_columns('citas')}:
        with op.batch_alter_table('citas') as batch_op:
            batch_op.add_column(sa.Column('canal', sa.String(), nullable=False, server_default='recepcion'))
    if not insp.has_table('preregistros'):
        op.create_table(
            'preregistros',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('folio', sa.String(), nullable=False),
            sa.Column('cita_id', sa.Integer(), sa.ForeignKey('citas.id'), nullable=False),
            sa.Column('paciente_id', sa.Integer(), sa.ForeignKey('pacientes.id'), nullable=False),
            sa.Column('curp', sa.String(), nullable=False),
            sa.Column('datos', sa.Text(), nullable=False),
            sa.Column('estado', sa.String(), nullable=False),
            sa.Column('revisado_por', sa.Integer(), sa.ForeignKey('usuarios.id'), nullable=True),
            sa.Column('revisado_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
        op.create_index('ix_preregistros_id', 'preregistros', ['id'])
        op.create_index('ix_preregistros_folio', 'preregistros', ['folio'], unique=True)
        op.create_index('ix_preregistros_cita_id', 'preregistros', ['cita_id'])
        op.create_index('ix_preregistros_paciente_id', 'preregistros', ['paciente_id'])


def downgrade() -> None:
    op.drop_table('preregistros')
    with op.batch_alter_table('citas') as batch_op:
        batch_op.drop_column('canal')
