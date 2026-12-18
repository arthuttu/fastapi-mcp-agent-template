"""Domain models for transit and weather data."""

from pydantic import AwareDatetime, BaseModel, Field

from commute.timezones import HELSINKI


class Departure(BaseModel):
    """A single upcoming public transport departure from a stop."""

    line: str = Field(description="Public line code, e.g. '550' or 'M1'")
    headsign: str | None = Field(
        default=None, description="Destination shown on the vehicle"
    )
    scheduled: AwareDatetime = Field(description="Timetable departure time")
    realtime: AwareDatetime = Field(
        description="Predicted departure time (equals scheduled if no realtime data)"
    )
    delay_s: int = Field(description="Delay in seconds; negative means early")
    realtime_confirmed: bool = Field(
        description="True if the time comes from live vehicle data"
    )

    def __str__(self) -> str:
        time = self.realtime.astimezone(HELSINKI)
        delay = f"{self.delay_s:+d}s" if self.delay_s else "on time"
        return f"{time:%H:%M}  {self.line:<4} {self.headsign or '?'}  ({delay})"


class Weather(BaseModel):
    """Current weather at a location."""

    temp_c: float = Field(description="Air temperature in °C")
    precip_mm: float = Field(ge=0, description="Precipitation in mm")
    wind_ms: float = Field(ge=0, description="Wind speed in m/s")
    description: str = Field(
        description="Short human-readable conditions, e.g. 'light rain'"
    )

    def __str__(self) -> str:
        return (
            f"{self.description}, {self.temp_c:.1f} °C, "
            f"{self.precip_mm:.1f} mm precipitation, {self.wind_ms:.1f} m/s wind"
        )


class Briefing(BaseModel):
    """Everything someone needs before leaving from a saved place."""

    alias: str = Field(description="Alias of the saved place, e.g. 'home'")
    departures: list[Departure] = Field(
        description="Next departures from the place's stop"
    )
    weather: Weather = Field(description="Current weather at the place")
    generated_at: AwareDatetime = Field(description="When this briefing was generated")

    def __str__(self) -> str:
        local = self.generated_at.astimezone(HELSINKI)
        lines = [
            f"{self.alias.title()} at {local:%H:%M %a %d %b}",
            f"  Weather: {self.weather}",
        ]
        lines += [f"  {dep}" for dep in self.departures] or ["  No departures found"]
        return "\n".join(lines)
