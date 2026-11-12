"""git 동기화. 임시 저장소(원격 하나 + PC 두 대)로 확인한다."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from promo import gitsync


def git(cwd: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def repos(tmp_path: Path) -> tuple[Path, Path, Path]:
    """(원격, 집 PC, 회사 PC)."""
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    home = tmp_path / "home"
    git(tmp_path, "clone", "-q", str(remote), str(home))
    for cmd in (("config", "user.name", "t"), ("config", "user.email", "t@t"), ("checkout", "-q", "-b", "main")):
        git(home, *cmd)
    (home / "shop.yaml").write_text("shop: {}\n")
    git(home, "add", "."), git(home, "commit", "-q", "-m", "init"), git(home, "push", "-q", "-u", "origin", "main")
    work = tmp_path / "work"
    git(tmp_path, "clone", "-q", str(remote), str(work))
    git(work, "config", "user.name", "t"), git(work, "config", "user.email", "t@t")
    return remote, home, work


def test_push_commits_only_media_and_data(repos):
    remote, home, work = repos
    (home / "media").mkdir(), (home / "data" / "posts").mkdir(parents=True)
    (home / "media" / "a.jpg").write_bytes(b"jpg")
    (home / "data" / "posts" / "p1.json").write_text("{}")
    (home / "shop.yaml").write_text("shop: {name: 고치는 중}\n")  # 사람이 고치던 파일
    (home / "notes.txt").write_text("내 메모")

    assert gitsync.push(home, "글 기록: p1") == ""
    files = git(remote, "ls-tree", "-r", "--name-only", "main").splitlines()
    assert sorted(files) == ["data/posts/p1.json", "media/a.jpg", "shop.yaml"]
    assert git(remote, "show", "main:shop.yaml") == "shop: {}"  # 고치던 내용은 올라가지 않았다
    assert (home / "shop.yaml").read_text() == "shop: {name: 고치는 중}\n"  # 그대로 남아 있다
    assert git(remote, "log", "-1", "--format=%s", "main") == "글 기록: p1"

    assert gitsync.push(home, "바뀐 것 없음") == ""  # 바뀐 게 없으면 커밋하지 않는다
    assert git(remote, "rev-list", "--count", "main") == "2"


def test_push_only_media_when_asked(repos):
    remote, home, _ = repos
    (home / "media").mkdir(), (home / "data").mkdir()
    (home / "media" / "a.jpg").write_bytes(b"jpg")
    (home / "data" / "p.json").write_text("{}")
    assert gitsync.push(home, "사진 추가", ["media"]) == ""
    assert git(remote, "ls-tree", "-r", "--name-only", "main").splitlines() == ["media/a.jpg", "shop.yaml"]


def test_two_pcs_do_not_lose_each_others_records(repos):
    remote, home, work = repos
    (home / "data").mkdir(), (work / "data").mkdir()
    (home / "data" / "mon.json").write_text("{}")
    assert gitsync.push(home, "집") == ""
    # 회사 PC 는 받지 않은 채로 자기 기록을 올린다 → 받고 나서 다시 올려야 한다
    (work / "data" / "wed.json").write_text("{}")
    (work / "shop.yaml").write_text("shop: {name: 회사에서 고치는 중}\n")
    assert gitsync.push(work, "회사") == ""
    files = git(remote, "ls-tree", "-r", "--name-only", "main").splitlines()
    assert "data/mon.json" in files and "data/wed.json" in files
    assert (work / "data" / "mon.json").exists()
    assert "회사에서 고치는 중" in (work / "shop.yaml").read_text()

    assert gitsync.pull(home) == ""
    assert (home / "data" / "wed.json").exists()


def test_no_remote_is_quiet(tmp_path):
    assert gitsync.pull(tmp_path) == "" and gitsync.push(tmp_path, "x") == ""
    assert gitsync.public_media_base(tmp_path) == ""
    git(tmp_path, "init", "-q", "-b", "main")
    assert gitsync.pull(tmp_path) == "" and gitsync.push(tmp_path, "x") == ""


@pytest.mark.parametrize(
    "remote",
    [
        "https://github.com/someone/shop-promo.git",
        "https://github.com/someone/shop-promo",
        "git@github.com:someone/shop-promo.git",
        "http://local_proxy@127.0.0.1:1234/git/someone/shop-promo",
    ],
)
def test_public_media_base(tmp_path, remote):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "remote", "add", "origin", remote)
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
    assert gitsync.public_media_base(tmp_path) == "https://raw.githubusercontent.com/someone/shop-promo/main/media/"
    assert gitsync.public_media_base(tmp_path, "https://cdn.example.com/img") == "https://cdn.example.com/img/"
