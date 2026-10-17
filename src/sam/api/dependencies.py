from fastapi import Request

from .services import BackendServices


def get_services(request: Request) -> BackendServices:
    return request.app.state.services
