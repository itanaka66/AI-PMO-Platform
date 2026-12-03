"""日本の営業日カレンダー。祝日・振替休日を考慮してデイリースクラムの開催日を管理する。"""
from __future__ import annotations

import datetime
import json
from pathlib import Path

_JP_HOLIDAYS: set[datetime.date] = {
    # 2025
    datetime.date(2025, 1, 1),
    datetime.date(2025, 1, 13),
    datetime.date(2025, 2, 11),
    datetime.date(2025, 2, 23),
    datetime.date(2025, 2, 24),  # 振替
    datetime.date(2025, 3, 20),
    datetime.date(2025, 4, 29),
    datetime.date(2025, 5, 3),
    datetime.date(2025, 5, 4),
    datetime.date(2025, 5, 5),
    datetime.date(2025, 5, 6),   # 振替
    datetime.date(2025, 7, 21),
    datetime.date(2025, 8, 11),
    datetime.date(2025, 9, 15),
    datetime.date(2025, 9, 23),
    datetime.date(2025, 10, 13),
    datetime.date(2025, 11, 3),
    datetime.date(2025, 11, 23),
    datetime.date(2025, 11, 24),  # 振替
    # 2026
    datetime.date(2026, 1, 1),
    datetime.date(2026, 1, 12),
    datetime.date(2026, 2, 11),
    datetime.date(2026, 2, 23),
    datetime.date(2026, 3, 20),
    datetime.date(2026, 4, 29),
    datetime.date(2026, 5, 3),
    datetime.date(2026, 5, 4),
    datetime.date(2026, 5, 5),
    datetime.date(2026, 5, 6),   # 振替 (5/3 日曜)
    datetime.date(2026, 7, 20),
    datetime.date(2026, 8, 11),
    datetime.date(2026, 9, 21),
    datetime.date(2026, 9, 23),
    datetime.date(2026, 10, 12),
    datetime.date(2026, 11, 3),
    datetime.date(2026, 11, 23),
    # 2027
    datetime.date(2027, 1, 1),
    datetime.date(2027, 1, 11),
    datetime.date(2027, 2, 11),
    datetime.date(2027, 2, 23),
    datetime.date(2027, 3, 21),
    datetime.date(2027, 4, 29),
    datetime.date(2027, 5, 3),
    datetime.date(2027, 5, 4),
    datetime.date(2027, 5, 5),
    datetime.date(2027, 7, 19),
    datetime.date(2027, 8, 11),
    datetime.date(2027, 9, 20),
    datetime.date(2027, 9, 23),
    datetime.date(2027, 10, 11),
    datetime.date(2027, 11, 3),
    datetime.date(2027, 11, 23),
}

_DEFAULT_CONFIG: dict = {
    "scrum_time": "09:00",
    "extra_holidays": [],
    "host_mode": "ai",
}

_WEEKDAY_JA = ["月", "火", "水", "木", "金", "土", "日"]


def is_business_day(d: datetime.date, extra_holidays: list[str] | None = None) -> bool:
    if d.weekday() >= 5:
        return False
    extra = {datetime.date.fromisoformat(s) for s in (extra_holidays or [])}
    return d not in _JP_HOLIDAYS and d not in extra


def next_business_day(
    from_date: datetime.date,
    extra_holidays: list[str] | None = None,
) -> datetime.date:
    d = from_date
    while not is_business_day(d, extra_holidays):
        d += datetime.timedelta(days=1)
    return d


def upcoming_scrum_dates(
    n: int = 10,
    from_date: datetime.date | None = None,
    extra_holidays: list[str] | None = None,
) -> list[datetime.date]:
    result: list[datetime.date] = []
    d = from_date or datetime.date.today()
    while len(result) < n:
        if is_business_day(d, extra_holidays):
            result.append(d)
        d += datetime.timedelta(days=1)
    return result


def format_date_ja(d: datetime.date) -> str:
    return f"{d.isoformat()} ({_WEEKDAY_JA[d.weekday()]})"


def load_config(config_path: Path) -> dict:
    if config_path.exists():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
            return {**_DEFAULT_CONFIG, **data}
        except Exception:
            pass
    return dict(_DEFAULT_CONFIG)


def save_config(config_path: Path, config: dict) -> None:
    config_path.write_text(
        json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
    )
