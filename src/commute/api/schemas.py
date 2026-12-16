"""Request and response schemas for the HTTP API."""

from pydantic import BaseModel, ConfigDict, Field


class LocationBase(BaseModel):
    """Shared fields for location requests and responses."""

    alias: str = Field(
        min_length=1, max_length=50, description="Short name, e.g. 'home'"
    )
    lat: float = Field(ge=-90, le=90, description="Latitude in degrees")
    lon: float = Field(ge=-180, le=180, description="Longitude in degrees")
    stop_id: str = Field(
        min_length=1,
        max_length=25,
        description="Digitransit GTFS stop ID, e.g. 'HSL:2112402'",
    )


class LocationRequest(LocationBase):
    """Body for saving a location. Saving an existing alias updates it."""


class LocationResponse(LocationBase):
    """A saved location as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
