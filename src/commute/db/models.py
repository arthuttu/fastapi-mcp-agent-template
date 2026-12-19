from sqlmodel import Field, SQLModel

# Stable names for indexes and constraints, so Alembic autogenerate is predictable.
SQLModel.metadata.naming_convention = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Location(SQLModel, table=True):
    """A saved place and the HSL stop used for its departures."""

    id: int | None = Field(default=None, primary_key=True)
    # Lengths match the API limits in api/schemas.py, so the database enforces them too.
    alias: str = Field(max_length=50, index=True, unique=True)
    lat: float
    lon: float
    stop_id: str = Field(max_length=25)
