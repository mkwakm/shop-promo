"""인스타그램 API. 가짜 HTTP 로 요청 순서와 오류 처리를 본다."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

import pytest
import requests

from promo.channels import PublishError
from promo.channels.instagram import Instagram, check_image_url


class Resp:
    def __init__(self, data: Any, status: int = 200, headers: dict | None = None):
        self._data, self.status_code, self.headers = data, status, headers or {}

    def json(self) -> Any:
        if isinstance(self._data, Exception):
            raise self._data
        return self._data

    def close(self) -> None:
        pass


class FakeGraph:
    """graph.instagram.com 흉내. calls 에 (메서드, 경로, 인자)를 남긴다."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict]] = []
        self.n = 0
        self.status_plan: dict[str, list[str]] = {}  # 컨테이너 id → 차례로 돌려줄 상태
        self.fail: dict[str, Any] = {}  # 경로 끝 → 오류 dict 또는 Exception
        self.refreshed = "REFRESHED"

    def _route(self, method: str, url: str, args: dict) -> Resp:
        path = url.split("graph.instagram.com/", 1)[1]
        path = path.split("/", 1)[1] if path.startswith("v") and "/" in path else path
        self.calls.append((method, path, {k: v for k, v in args.items() if k != "access_token"}))
        assert args.get("access_token"), "토큰 없이 요청함"
        for suffix, err in self.fail.items():
            if path.endswith(suffix):
                if isinstance(err, Exception):
                    raise err
                return Resp({"error": err}, 400)
        if path == "refresh_access_token":
            return Resp({"access_token": self.refreshed, "token_type": "bearer", "expires_in": 5184000})
        if path == "me":
            return Resp({"data": [{"user_id": "1789", "username": "moonlight_cafe"}]})
        if method == "POST" and path == "1789/media":
            self.n += 1
            return Resp({"id": f"c{self.n}"})
        if method == "POST" and path == "1789/media_publish":
            return Resp({"id": "media99"})
        if method == "GET" and path == "media99":
            return Resp({"permalink": "https://www.instagram.com/p/ABC/"})
        if method == "GET" and path.startswith("c"):
            plan = self.status_plan.get(path, [])
            return Resp({"status_code": plan.pop(0) if plan else "FINISHED"})
        return Resp({"error": {"message": f"unknown {path}", "code": 1}}, 400)

    def get(self, url: str, params: dict | None = None, timeout: Any = None, **kw: Any) -> Resp:
        return self._route("GET", url, params or {})

    def post(self, url: str, data: dict | None = None, timeout: Any = None, **kw: Any) -> Resp:
        return self._route("POST", url, data or {})


def make(tmp_path, graph: FakeGraph, token: str = "TOKEN", now: datetime | None = None) -> Instagram:
    return Instagram(token, tmp_path / ".tokens", session=graph, sleep=lambda s: None, now=lambda: now or datetime(2026, 11, 12, 11, 0))


def test_single_image_flow(tmp_path):
    g = FakeGraph()
    result = make(tmp_path, g).publish(["https://img/a.jpg"], "글")
    assert (result.status, result.url) == ("published", "https://www.instagram.com/p/ABC/")
    assert [(m, p) for m, p, _ in g.calls] == [
        ("GET", "me"),
        ("POST", "1789/media"),
        ("GET", "c1"),
        ("POST", "1789/media_publish"),
        ("GET", "media99"),
    ]
    assert g.calls[1][2] == {"image_url": "https://img/a.jpg", "caption": "글"}
    assert g.calls[3][2] == {"creation_id": "c1"}


def test_carousel_flow_and_waits_for_processing(tmp_path):
    g = FakeGraph()
    g.status_plan = {"c1": ["IN_PROGRESS", "IN_PROGRESS", "FINISHED"]}
    result = make(tmp_path, g).publish(["https://img/a.jpg", "https://img/b.jpg", "https://img/c.jpg"], "글")
    assert result.status == "published"
    posts = [(p, a) for m, p, a in g.calls if m == "POST"]
    assert posts[0] == ("1789/media", {"image_url": "https://img/a.jpg", "is_carousel_item": "true"})
    assert posts[2] == ("1789/media", {"image_url": "https://img/c.jpg", "is_carousel_item": "true"})
    assert posts[3] == ("1789/media", {"media_type": "CAROUSEL", "children": "c1,c2,c3", "caption": "글"})
    assert posts[4] == ("1789/media_publish", {"creation_id": "c4"})
    assert [p for m, p, _ in g.calls if m == "GET" and p == "c1"] == ["c1", "c1", "c1"]  # 끝날 때까지 물어봄


def test_processing_error_stops_before_publish(tmp_path):
    g = FakeGraph()
    g.status_plan = {"c1": ["ERROR"]}
    with pytest.raises(PublishError, match="처리하지 못했습니다") as e:
        make(tmp_path, g).publish(["https://img/a.jpg"], "글")
    assert not e.value.sent_maybe
    assert not any(p.endswith("media_publish") for _, p, _ in g.calls)


def test_no_photo_no_token(tmp_path):
    with pytest.raises(PublishError, match="사진 없이"):
        make(tmp_path, FakeGraph()).publish([], "글")
    with pytest.raises(PublishError, match="INSTAGRAM_ACCESS_TOKEN"):
        make(tmp_path, FakeGraph(), token="").publish(["https://img/a.jpg"], "글")


def test_expired_token_and_permission_messages(tmp_path):
    g = FakeGraph()
    g.fail = {"me": {"message": "Error validating access token: Session has expired", "code": 190}}
    with pytest.raises(PublishError, match="토큰이 만료"):
        make(tmp_path, g).publish(["https://img/a.jpg"], "글")
    g = FakeGraph()
    g.fail = {"1789/media": {"message": "(#10) Application does not have permission for this action", "code": 10}}
    with pytest.raises(PublishError, match="instagram_business_content_publish"):
        make(tmp_path, g).publish(["https://img/a.jpg"], "글")


def test_publish_step_failures_are_classified(tmp_path):
    # 인스타그램이 "안 된다"고 분명히 답함 → 안 올라간 것 → 다시 시도해도 된다
    g = FakeGraph()
    g.fail = {"media_publish": {"message": "Application request limit reached", "code": 4}}
    with pytest.raises(PublishError, match="한도") as e:
        make(tmp_path, g).publish(["https://img/a.jpg"], "글")
    assert not e.value.sent_maybe
    # 답을 못 받음 → 올라갔는지 모름 → 자동으로 다시 올리면 안 된다
    g = FakeGraph()
    g.fail = {"media_publish": requests.ConnectionError("reset")}
    with pytest.raises(PublishError) as e:
        make(tmp_path / "b", g).publish(["https://img/a.jpg"], "글")
    assert e.value.sent_maybe
    # 올라간 뒤 주소만 못 얻음 → 성공으로 본다
    g = FakeGraph()
    g.fail = {"media99": {"message": "temporary", "code": 2}}
    result = make(tmp_path / "c", g).publish(["https://img/a.jpg"], "글")
    assert (result.status, result.url) == ("published", "")


def test_token_refresh_lifecycle(tmp_path):
    g = FakeGraph()
    t0 = datetime(2026, 11, 1, 11, 0)
    make(tmp_path, g, now=t0).publish(["https://img/a.jpg"], "글")
    state = json.loads((tmp_path / ".tokens" / "instagram.json").read_text())
    assert state["token"] == "TOKEN" and state["obtained"].startswith("2026-11-01")
    assert not any(p == "refresh_access_token" for _, p, _ in g.calls)  # 처음 본 토큰은 바로 늘리지 않는다

    g2 = FakeGraph()
    make(tmp_path, g2, now=t0 + timedelta(days=3)).publish(["https://img/a.jpg"], "글")
    assert not any(p == "refresh_access_token" for _, p, _ in g2.calls)  # 아직 이르다
    assert ("GET", "me") not in [(m, p) for m, p, _ in g2.calls]  # 계정 id 는 기억해 둔 것을 쓴다

    g3 = FakeGraph()
    make(tmp_path, g3, now=t0 + timedelta(days=8)).publish(["https://img/a.jpg"], "글")
    assert g3.calls[0][1] == "refresh_access_token"
    state = json.loads((tmp_path / ".tokens" / "instagram.json").read_text())
    assert state["token"] == "REFRESHED" and state["obtained"].startswith("2026-11-09")

    # .env 의 토큰을 새로 바꿔 적으면 저장해 둔 것(늘린 토큰·계정 id)을 버린다
    g4 = FakeGraph()
    ig = make(tmp_path, g4, token="NEWTOKEN", now=t0 + timedelta(days=9))
    assert ig.token == "NEWTOKEN"
    ig.publish(["https://img/a.jpg"], "글")
    assert g4.calls[0][1] == "me"


def test_refresh_failure_does_not_block_publishing(tmp_path):
    t0 = datetime(2026, 11, 1, 11, 0)
    make(tmp_path, FakeGraph(), now=t0).publish(["https://img/a.jpg"], "글")
    g = FakeGraph()
    g.fail = {"refresh_access_token": requests.Timeout("slow")}
    result = make(tmp_path, g, now=t0 + timedelta(days=30)).publish(["https://img/a.jpg"], "글")
    assert result.status == "published"


def test_check_image_url():
    class S:
        def __init__(self, resp: Any):
            self.resp = resp

        def get(self, url: str, **kw: Any) -> Any:
            if isinstance(self.resp, Exception):
                raise self.resp
            return self.resp

    assert check_image_url("u", S(Resp(None, 200, {"content-type": "image/jpeg"}))) == ""
    assert "404" in check_image_url("u", S(Resp(None, 404)))
    assert "비공개" in check_image_url("u", S(Resp(None, 404)))
    assert "JPEG" in check_image_url("u", S(Resp(None, 200, {"content-type": "text/html"})))
    assert "연결하지 못했습니다" in check_image_url("u", S(requests.ConnectionError()))
