"""사진 준비와 고르기.

photos/ 에 아무 사진이나 넣으면(휴대폰 원본 그대로) media/ 에 올릴 수 있는 모양으로 바꿔 둔다.
- JPEG 로(인스타그램 API 는 JPEG 만 받는다), 긴 변 1440px 까지
- 가로세로 비율을 인스타그램이 받는 범위(4:5 ~ 1.91:1)로 가운데를 기준으로 자른다
- 찍은 위치(GPS) 같은 사진 속 정보는 지운다 — 공개되는 파일이다

두 폴더의 역할
- photos/  원본을 넣는 곳. **이 PC 에만 있다**(.gitignore). 원본에는 위치 정보가 있을 수 있고 용량도 크다.
- media/   바꾼 사진(<해시>.jpg)과 그 설명(<해시>.json: 원래 이름·태그·크기). **GitHub 에 올라간다.**
           사진 목록은 여기서 읽으므로, 원본이 없는 다른 PC 에서도 같은 사진으로 글을 쓴다.
           사진마다 파일을 따로 둔 것은 PC 두 대가 각자 사진을 더해도 git 이 부딪히지 않게 하려는 것.
- 지운 사진은 media/<해시>.removed 로 표시한다. 원본이 남아 있는 PC 에서 되살아나지 않게.

태그는 폴더 이름과 파일 이름에서 얻는다: photos/메뉴/딸기라떼.jpg → [메뉴, 딸기라떼]
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from PIL import Image, ImageOps

try:  # 아이폰 HEIC
    from pillow_heif import register_heif_opener

    register_heif_opener()
    HEIF_OK = True
except Exception:  # pragma: no cover - 설치 안 된 환경
    HEIF_OK = False

EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp"}
MIN_RATIO = 4 / 5  # 세로로 가장 긴 것
MAX_RATIO = 1.91  # 가로로 가장 긴 것
MAX_SIDE = 1440
MIN_SIDE = 320


@dataclass
class Photo:
    file: str  # media/ 안의 파일 이름
    source: str  # photos/ 기준 원본 경로
    tags: list[str]
    width: int
    height: int

    @property
    def label(self) -> str:
        """글쓴이에게 보여 줄 사진 설명(원본 경로에서 확장자만 뺀 것)."""
        return re.sub(r"\.[^.]+$", "", self.source)


def tags_of(rel: Path) -> list[str]:
    tags: list[str] = []
    for part in rel.parts[:-1]:
        tags.append(part.strip())
    stem = rel.stem
    stem = re.sub(r"[\s_\-]*\(?\d+\)?$", "", stem)  # 딸기라떼2, 딸기라떼 (3), 딸기라떼_01
    for word in re.split(r"[\s_\-,·]+", stem):
        word = word.strip()
        # IMG_1234, 20261112_101010 같은 카메라 이름은 뜻이 없다
        if word and not re.fullmatch(r"(?i)(img|dsc|kakaotalk|photo|image|pxl|screenshot)?\d*", word):
            tags.append(word)
    seen: list[str] = []
    for t in tags:
        if t and t not in seen:
            seen.append(t)
    return seen


def fit_box(width: int, height: int) -> tuple[int, int, int, int]:
    """비율이 범위를 벗어나면 가운데를 기준으로 자를 상자(left, top, right, bottom)."""
    ratio = width / height
    if ratio < MIN_RATIO:  # 너무 길쭉한 세로 → 위아래를 자른다
        new_h = int(round(width / MIN_RATIO))
        top = (height - new_h) // 2
        return 0, top, width, top + new_h
    if ratio > MAX_RATIO:  # 너무 넓은 가로 → 양옆을 자른다
        new_w = int(round(height * MAX_RATIO))
        left = (width - new_w) // 2
        return left, 0, left + new_w, height
    return 0, 0, width, height


def normalize(src: Path, dest: Path) -> tuple[int, int]:
    """원본 하나를 올릴 수 있는 JPEG 로 바꿔 dest 에 쓴다. (가로, 세로)를 돌려준다."""
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)  # 휴대폰 세로 사진이 눕지 않게
        if im.mode in ("RGBA", "LA", "P"):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            im = bg
        else:
            im = im.convert("RGB")
        im = im.crop(fit_box(*im.size))
        if max(im.size) > MAX_SIDE:
            im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        dest.parent.mkdir(parents=True, exist_ok=True)
        # 새 이미지로 저장하므로 EXIF(GPS 포함)는 따라가지 않는다
        im.save(dest, "JPEG", quality=88, optimize=True, progressive=False)
        return im.size


def _sha(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def _read_meta(path: Path) -> Photo | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Photo(
            file=str(data["file"]),
            source=str(data["source"]),
            tags=[str(t) for t in data.get("tags") or []],
            width=int(data["width"]),
            height=int(data["height"]),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_meta(media_dir: Path, photo: Photo) -> None:
    path = media_dir / (Path(photo.file).stem + ".json")
    text = json.dumps(asdict(photo), ensure_ascii=False, indent=2) + "\n"
    try:
        if path.read_text(encoding="utf-8") == text:
            return  # 안 바뀌었으면 건드리지 않는다(쓸데없는 커밋이 안 생기게)
    except OSError:
        pass
    path.write_text(text, encoding="utf-8")


def load_media(media_dir: Path) -> list[Photo]:
    """media/ 에 있는 사진 목록(원본이 이 PC 에 없어도)."""
    photos: list[Photo] = []
    if not media_dir.exists():
        return photos
    for meta in sorted(media_dir.glob("*.json")):
        photo = _read_meta(meta)
        if photo is not None and (media_dir / photo.file).exists():
            photos.append(photo)
    photos.sort(key=lambda p: (p.source, p.file))
    return photos


def sync_media(photos_dir: Path, media_dir: Path) -> tuple[list[Photo], list[str]]:
    """photos/ 의 새 원본을 media/ 로 바꿔 담고, media/ 의 전체 사진 목록을 돌려준다.

    (사진 목록, 문제 있는 파일 안내). 파일 이름은 원본 내용의 해시라서 같은 사진은 다시 만들지 않는다.
    원본의 이름·폴더를 바꾸면 태그만 따라 바뀐다. 원본을 지워도 media/ 의 사진은 남는다
    (이미 올라간 글이 그 주소를 쓴다) — 빼려면 remove_photos.
    """
    problems: list[str] = []
    media_dir.mkdir(parents=True, exist_ok=True)
    if photos_dir.exists():
        seen: set[str] = set()
        for src in sorted(p for p in photos_dir.rglob("*") if p.is_file()):
            ext = src.suffix.lower()
            if ext not in EXTS:
                continue
            rel = src.relative_to(photos_dir)
            if ext in (".heic", ".heif") and not HEIF_OK:
                problems.append(f"{rel}: 아이폰 사진(HEIC)을 읽으려면 pillow-heif 가 필요합니다.")
                continue
            stem = _sha(src)
            name = f"{stem}.jpg"
            if name in seen:  # 같은 사진을 두 폴더에 넣은 경우
                continue
            if (media_dir / f"{stem}.removed").exists():  # 빼기로 한 사진
                continue
            dest = media_dir / name
            try:
                if dest.exists():
                    with Image.open(dest) as im:
                        size = im.size
                else:
                    with Image.open(src) as probe:
                        if min(ImageOps.exif_transpose(probe).size) < MIN_SIDE:
                            problems.append(f"{rel}: 사진이 너무 작습니다({probe.size[0]}×{probe.size[1]}). 건너뜁니다.")
                            continue
                    size = normalize(src, dest)
            except Exception as e:  # 깨진 파일 하나 때문에 멈추지 않는다
                problems.append(f"{rel}: 사진을 읽지 못했습니다 ({e.__class__.__name__}).")
                continue
            seen.add(name)
            _write_meta(media_dir, Photo(file=name, source=rel.as_posix(), tags=tags_of(rel), width=size[0], height=size[1]))
    return load_media(media_dir), problems


def remove_photos(media_dir: Path, pattern: str) -> list[Photo]:
    """이름(원래 경로)에 pattern 이 들어 있는 사진을 뺀다. 뺀 사진 목록을 돌려준다."""
    removed: list[Photo] = []
    needle = _squash(pattern)
    if not needle:
        return removed
    for photo in load_media(media_dir):
        if needle not in _squash(photo.source) and needle != Path(photo.file).stem:
            continue
        stem = Path(photo.file).stem
        (media_dir / f"{stem}.removed").write_text("", encoding="utf-8")
        for ext in (".jpg", ".json"):
            try:
                (media_dir / f"{stem}{ext}").unlink()
            except OSError:
                pass
        removed.append(photo)
    return removed


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def matches_key(photo: Photo, key: str) -> bool:
    """사진 태그가 항목 이름(메뉴 이름 등)을 가리키는가. '딸기 라떼' 와 '딸기라떼' 는 같다."""
    k = _squash(key)
    if len(k) < 2:
        return False
    return any(k == t or (len(t) >= 2 and (k in t or t in k)) for t in map(_squash, photo.tags))


def pick_photos(
    photos: list[Photo],
    want_tags: list[str],
    key: str,
    counts: dict[str, tuple[int, str]],
    n: int,
    other_keys: list[str] | None = None,
) -> list[Photo]:
    """주제에 맞는 사진을 n 장까지. 같은 조건이면 덜 쓴 것 → 오래 전에 쓴 것부터.

    1) 항목 이름(key)이 태그에 있는 사진이 있으면 그것만 쓴다(추천 메뉴 글에는 그 메뉴 사진만).
    2) 없으면 주제 태그가 맞는 사진부터, 모자라면 나머지 사진으로 채운다.
       이때 **다른 항목의 사진은 뺀다**(아메리카노 글에 딸기라떼 사진이 실리면 안 된다).
    3) 그래도 하나도 없으면 아무 사진이나(인스타그램은 사진 없이는 못 올린다). 글쓴이는 사진에
       붙은 이름을 보므로 다른 것인 척 쓰지 않는다.
    """
    if n <= 0 or not photos:
        return []

    def by_use(group: list[Photo]) -> list[Photo]:
        def tag_rank(p: Photo) -> int:
            ranks = [i for i, tag in enumerate(want_tags) if tag in p.tags]
            return min(ranks) if ranks else len(want_tags)

        return sorted(
            group,
            key=lambda p: (counts.get(p.file, (0, ""))[0], counts.get(p.file, (0, ""))[1], tag_rank(p), p.source),
        )

    if key:
        own = [p for p in photos if matches_key(p, key)]
        if own:
            return by_use(own)[:n]

    others = [k for k in (other_keys or []) if _squash(k) != _squash(key)]
    neutral = [p for p in photos if not any(matches_key(p, k) for k in others)]
    if not neutral:
        return by_use(photos)[:n]
    tagged = [p for p in neutral if any(tag in p.tags for tag in want_tags)]
    rest = [p for p in neutral if p not in tagged]
    return (by_use(tagged) + by_use(rest))[:n]
