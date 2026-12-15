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
    """Insert the Location, or update the existing one with the same alias.

    Not atomic: two concurrent upserts for a new alias can both miss the lookup,
    and the second commit then fails with an IntegrityError.
    """
    existing = await get_by_alias(session, location.alias)
    if existing is None:
        target = location
        session.add(target)
    else:
        existing.sqlmodel_update(location.model_dump(exclude={"id"}))
        target = existing
    await session.commit()
    await session.refresh(target)
    return target


async def delete(session: AsyncSession, location: Location) -> None:
    """Delete a Location."""
    await session.delete(location)
    await session.commit()
