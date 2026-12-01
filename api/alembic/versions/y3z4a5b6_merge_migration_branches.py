"""merge scanner-cleanup and provider-connection migration branches

Revision ID: y3z4a5b6
Revises: x1y2z3a4, x2y3z4a5
Create Date: 2026-12-01 14:37:37.125252

"""
from typing import Sequence, Union



revision: str = "y3z4a5b6"
down_revision: Union[str, None, Sequence[str]] = ("x1y2z3a4", "x2y3z4a5")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
