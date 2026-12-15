from sqlmodel import Field, SQLModel


class Location(SQLModel, table=True):
    """Table to store the location and stop_id"""

    id: int | None = Field(default=None, primary_key=True)
    alias: str = Field(index=True, unique=True)
    lat: float
    lon: float
    stop_id: str
