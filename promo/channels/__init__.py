"""채널별 발행. 모두 PublishResult 를 돌려주거나 PublishError 를 던진다."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class PublishResult:
    status: str  # 'published' | 'drafted'
    url: str = ""


class PublishError(Exception):
    """올리지 못했다. 메시지는 사용자가 그대로 읽는다.

    sent_maybe=True 면 "올라갔을 수도 있다"는 뜻 — 자동으로 다시 올리지 않는다(같은 글이 두 번 올라간다).
    network=True 면 답을 못 받은 것(연결 끊김·시간 초과) — 요청이 저쪽에 닿았는지 알 수 없다.
    """

    def __init__(
        self,
        message: str,
        *,
        sent_maybe: bool = False,
        need_login: bool = False,
        network: bool = False,
    ):
        super().__init__(message)
        self.sent_maybe = sent_maybe
        self.need_login = need_login
        self.network = network
