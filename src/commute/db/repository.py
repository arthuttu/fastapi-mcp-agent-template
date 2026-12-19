from sqlalchemy.dialects.postgresql import insert
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from commute.db.models import Location


async def get_by_alias(session: AsyncSession, alias: str) -> Location | None:
    """Get a Location by its alias."""
    result = await session.exec(select(Location).where(Location.alias == alias))
    return result.first()


async def list_all(session: AsyncSession) -> list[Location]:
    """List all Location entries."""
    result = await session.exec(select(Location))
    return list(result.all())


async def upsert(session: AsyncSession, location: Location) -> Location:
    """Insert the Location, or update the existing one with the same alias."""
    values = location.model_dump(exclude={"id"})
    statement = (
        insert(Location)
        .values(**values)
        .on_conflict_do_update(
            index_elements=[Location.alias],
            set_={key: values[key] for key in ("lat", "lon", "stop_id")},
        )
        .returning(Location)
    )
    # populate_existing refreshes an object already in the session with the returned row.
    statement = statement.execution_options(populate_existing=True)
    result = await session.exec(statement)
    target = result.scalars().one()
    await session.commit()
    return target


async def delete(session: AsyncSession, location: Location) -> None:
    """Delete a Location."""
    await session.delete(location)
    await session.commit()
