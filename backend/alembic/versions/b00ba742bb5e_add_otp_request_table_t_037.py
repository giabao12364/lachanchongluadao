"""add otp_request table (T-037)

Revision ID: b00ba742bb5e
Revises: a11c0d4e2c82
Create Date: 2026-10-06 05:45:33.974785

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b00ba742bb5e'
down_revision: Union[str, None] = 'a11c0d4e2c82'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # otp_request was already created in the initial schema migration.
    pass


def downgrade() -> None:
    # Keep otp_request because it belongs to the initial schema migration.
    pass