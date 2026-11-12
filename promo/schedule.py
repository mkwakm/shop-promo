"""언제 새 글을 쓸지.

작업 스케줄러는 매일 같은 시각에 프로그램을 깨우고, 올리는 날인지는 여기서 판단한다.
PC 가 꺼져 있어 제때 못 돌았으면 며칠(catch_up_days) 안에서는 켜졌을 때 올린다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from .config import DAYS, Schedule
from .models import Post


def latest_slot(now: datetime, schedule: Schedule) -> datetime | None:
    """now 이전(같은 시각 포함)의 가장 최근 발행 예정 시각. 2주 안에 없으면 None."""
    for back in range(0, 15):
        day = now - timedelta(days=back)
        if DAYS[day.weekday()] not in schedule.days:
            continue
        slot = day.replace(hour=schedule.hour, minute=schedule.minute, second=0, microsecond=0)
        if slot <= now:
            return slot
    return None


def due_slot(now: datetime, posts: list[Post], schedule: Schedule) -> datetime | None:
    """새 글을 써야 하면 그 예정 시각을, 아니면 None.

    - 가장 최근 예정일 이후로(그 날 포함) 만든 글이 없고
    - 그 예정 시각이 catch_up_days 보다 오래되지 않았을 때

    날짜로 견준다: 올리는 날 아침에 손으로 한 편 올렸으면(--force) 그 날 몫은 한 것으로 본다.
    """
    slot = latest_slot(now, schedule)
    if slot is None:
        return None
    if now - slot > timedelta(days=schedule.catch_up_days, hours=12):
        return None
    slot_day = slot.date().isoformat()
    for post in posts:
        if post.created_at[:10] >= slot_day:
            return None
    return slot


def next_slot(now: datetime, schedule: Schedule) -> datetime | None:
    for ahead in range(0, 15):
        day = now + timedelta(days=ahead)
        if DAYS[day.weekday()] not in schedule.days:
            continue
        slot = day.replace(hour=schedule.hour, minute=schedule.minute, second=0, microsecond=0)
        if slot > now:
            return slot
    return None
