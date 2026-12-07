"""add v2 ai recommendations and duplicate candidates

Revision ID: 219d2e8b41d9
Revises: 73aee0214046
Create Date: 2026-12-07 10:44:20.993573

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '219d2e8b41d9'
down_revision: Union[str, Sequence[str], None] = '73aee0214046'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema with additive Version 2 AI tables."""
    op.create_table(
        'ai_recommendations',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('defect_id', sa.String(length=20), nullable=False),
        sa.Column('recommendation_type', sa.String(length=50), nullable=False),
        sa.Column('recommended_severity', sa.String(length=20), nullable=False),
        sa.Column('recommended_priority', sa.String(length=20), nullable=False),
        sa.Column('recommended_module', sa.String(length=100), nullable=False),
        sa.Column('recommended_summary', sa.Text(), nullable=False),
        sa.Column('recommended_tags', sa.JSON(), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.Column('provider', sa.String(length=50), nullable=False),
        sa.Column('model', sa.String(length=100), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('decided_severity', sa.String(length=20), nullable=True),
        sa.Column('decided_priority', sa.String(length=20), nullable=True),
        sa.Column('decided_module', sa.String(length=100), nullable=True),
        sa.Column('decision_notes', sa.Text(), nullable=True),
        sa.Column('sanitized_payload_meta', sa.JSON(), nullable=True),
        sa.Column('raw_response_meta', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('decided_by', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['decided_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['defect_id'], ['defects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('ai_recommendations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_ai_recommendations_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_ai_recommendations_decided_by'), ['decided_by'], unique=False)
        batch_op.create_index(batch_op.f('ix_ai_recommendations_defect_id'), ['defect_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_ai_recommendations_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_ai_recommendations_status'), ['status'], unique=False)

    op.create_table(
        'duplicate_candidates',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('source_defect_id', sa.String(length=20), nullable=False),
        sa.Column('candidate_defect_id', sa.String(length=20), nullable=False),
        sa.Column('similarity_score', sa.Float(), nullable=False),
        sa.Column('explanation', sa.JSON(), nullable=True),
        sa.Column('confirmed_status', sa.String(length=30), nullable=False),
        sa.Column('confirmed_by', sa.Integer(), nullable=True),
        sa.Column('confirmation_notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('confirmed_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            'source_defect_id != candidate_defect_id',
            name='ck_duplicate_candidate_distinct_defects',
        ),
        sa.CheckConstraint(
            'similarity_score >= 0.0 AND similarity_score <= 1.0',
            name='ck_duplicate_candidate_score_range',
        ),
        sa.ForeignKeyConstraint(['candidate_defect_id'], ['defects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['confirmed_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['source_defect_id'], ['defects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('source_defect_id', 'candidate_defect_id', name='uq_duplicate_candidate_pair'),
    )
    with op.batch_alter_table('duplicate_candidates', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_duplicate_candidates_candidate_defect_id'), ['candidate_defect_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_duplicate_candidates_confirmed_by'), ['confirmed_by'], unique=False)
        batch_op.create_index(batch_op.f('ix_duplicate_candidates_confirmed_status'), ['confirmed_status'], unique=False)
        batch_op.create_index(batch_op.f('ix_duplicate_candidates_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_duplicate_candidates_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_duplicate_candidates_source_defect_id'), ['source_defect_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema by removing Version 2 AI tables while preserving V1 tables."""
    with op.batch_alter_table('duplicate_candidates', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_duplicate_candidates_source_defect_id'))
        batch_op.drop_index(batch_op.f('ix_duplicate_candidates_id'))
        batch_op.drop_index(batch_op.f('ix_duplicate_candidates_created_at'))
        batch_op.drop_index(batch_op.f('ix_duplicate_candidates_confirmed_status'))
        batch_op.drop_index(batch_op.f('ix_duplicate_candidates_confirmed_by'))
        batch_op.drop_index(batch_op.f('ix_duplicate_candidates_candidate_defect_id'))

    op.drop_table('duplicate_candidates')

    with op.batch_alter_table('ai_recommendations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_ai_recommendations_status'))
        batch_op.drop_index(batch_op.f('ix_ai_recommendations_id'))
        batch_op.drop_index(batch_op.f('ix_ai_recommendations_defect_id'))
        batch_op.drop_index(batch_op.f('ix_ai_recommendations_decided_by'))
        batch_op.drop_index(batch_op.f('ix_ai_recommendations_created_at'))

    op.drop_table('ai_recommendations')
