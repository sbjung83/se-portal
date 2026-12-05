"""기준점: 2026-12-05 스키마 (create_all + database._ensure_column 로 만든 상태)

이 버전 이전의 열 추가는 init_db() 의 _ensure_column 에 남아 있다. 이후 변경은 모두 마이그레이션으로.

Revision ID: 0001
Revises:
Create Date: 2026-12-05
"""
revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
