import httpx
from fastapi import Request


def get_client(request: Request) -> httpx.AsyncClient:
    """Get the shared HTTP client for making requests."""
    return request.app.state.resources.http_client
