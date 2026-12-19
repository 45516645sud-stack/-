"""수집기 공통 인터페이스. 사이트별 수집기는 이 클래스를 상속한다."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class BlockedError(RuntimeError):
    """403/429 등 차단 징후. 이 예외가 나면 해당 사이트 수집을 멈추고 알린다."""


@dataclass
class Listing:
    source: str
    source_id: str
    keyword: str
    title: str
    price: int
    url: str
    status: str = "판매중"          # 판매중 / 예약중 / 판매완료 / 삭제됨
    location: str | None = None
    posted_at: str | None = None
    description: str | None = None

    def as_dict(self) -> dict:
        return self.__dict__.copy()


class Collector(ABC):
    name: str  # "bunjang", "daangn"

    @abstractmethod
    def search(self, keyword: str, *, include_sold: bool = True, limit: int = 100) -> list[Listing]:
        """키워드로 매물 목록을 가져온다. 시세 계산을 위해 판매완료도 가능하면 포함."""

    @abstractmethod
    def get_status(self, source_id: str) -> str:
        """매물 하나의 현재 상태(판매중/예약중/판매완료/삭제됨)를 돌려준다."""
