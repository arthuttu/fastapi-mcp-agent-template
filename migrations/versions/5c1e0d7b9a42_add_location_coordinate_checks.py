"""add coordinate range checks to location

Revision ID: 5c1e0d7b9a42
Revises: a8a87de391b0
Create Date: 2026-12-20 12:00:00

Hand-written: Alembic autogenerate does not detect CHECK constraints.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5c1e0d7b9a42"
down_revision: str | Sequence[str] | None = "a8a87de391b0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Reject latitudes outside -90..90 and longitudes outside -180..180."""
    op.create_check_constraint(
        "ck_location_lat_range", "location", "lat BETWEEN -90 AND 90"
    )
    op.create_check_constraint(
        "ck_location_lon_range", "location", "lon BETWEEN -180 AND 180"
    )


def downgrade() -> None:
    """Remove the coordinate range checks."""
    op.drop_constraint("ck_location_lon_range", "location", type_="check")
    op.drop_constraint("ck_location_lat_range", "location", type_="check")
