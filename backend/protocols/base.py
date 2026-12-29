from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import ClassVar

import httpx


@dataclass(frozen=True)
class Connection:
    base_url: str
    api_key: str = field(repr=False)


@dataclass(frozen=True)
class ImageParams:
    model: str
    prompt: str
    aspect_ratio: str = "16:9"
    resolution: str = "2K"
    reference_images: tuple[tuple[str, bytes], ...] = field(default=(), repr=False)
    n: int = 1


class ImageProtocol(ABC):
    id: ClassVar[str]
    name: ClassVar[str]

    @abstractmethod
    def build_request(self, connection: Connection, params: ImageParams) -> httpx.Request:
        ...

    @abstractmethod
    def parse_response(self, response: httpx.Response) -> tuple[bytes | str, ...]:
        """Return image bytes or download URLs in response order."""
        ...
