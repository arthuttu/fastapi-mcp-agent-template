import httpx
from fastapi import Request


def get_digitransit_client(request: Request) -> httpx.AsyncClient:
    """Get the shared Digitransit client, which sends the subscription key."""
    return request.app.state.resources.digitransit_client


def get_weather_client(request: Request) -> httpx.AsyncClient:
    """Get the shared keyless client for Open-Meteo."""
    return request.app.state.resources.weather_client
