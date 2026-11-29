"""合成赛程数据访问层：只读取 data/ 下的固定文件，不发任何网络请求。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

STATUS_LABELS = {"scheduled": "未开始", "live": "进行中", "final": "已结束"}
STATUS_ORDER = ["scheduled", "live", "final"]
COMPETITIONS = ["全部", "常规赛", "季中锦标赛", "季后赛"]

# 可观看时段：key -> (展示文案, 起始分钟, 结束分钟)，结束小于起始表示跨午夜
TIME_WINDOWS = {
    "all": ("不限时段", None, None),
    "09:00-11:00": ("09:00–11:00", 9 * 60, 11 * 60),
    "19:00-23:30": ("19:00–23:30", 19 * 60, 23 * 60 + 30),
    "22:00-02:00": ("22:00–02:00（跨午夜）", 22 * 60, 2 * 60),
}

# 榜单快捷时段（只用于首页筛选，不写回已保存偏好）
VIEW_WINDOWS = {
    "evening": ("今晚 19:00–23:30", 19 * 60, 23 * 60 + 30),
    "morning": ("明早 06:00–12:00", 6 * 60, 12 * 60),
}

# 首页筛选选项顺序；pref 表示「跟随已保存的常看时段」
VIEW_OPTIONS = [
    {"key": "all", "label": "全部", "detail": "不限时段"},
    {"key": "pref", "label": "按偏好", "detail": "跟随偏好"},
    {"key": "evening", "label": "今晚", "detail": "19:00–23:30"},
    {"key": "morning", "label": "明早", "detail": "06:00–12:00"},
]
VIEW_KEYS = [item["key"] for item in VIEW_OPTIONS]


def _load(name: str):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


class Dataset:
    def __init__(self) -> None:
        payload = _load("games.json")
        self.timezone: str = payload["timezone"]
        self.current_date: str = payload["currentDate"]
        self.duration_min: int = payload["durationMin"]
        self.teams: dict = _load("teams.json")
        self.games: list[dict] = payload["games"]
        self.scenes: list[dict] = _load("live-scenes.json")
        self._by_id = {game["id"]: game for game in self.games}
        self._by_date: dict[str, list[dict]] = {}
        for game in self.games:
            self._by_date.setdefault(game["date"], []).append(game)
        for items in self._by_date.values():
            items.sort(key=lambda g: g["tipoff"])
        self.dates = sorted(self._by_date)
        for game in self.games:
            game.update(self._timing(game))

    # ------------------------------------------------------------------ timing
    def _timing(self, game: dict) -> dict:
        start = datetime.fromisoformat(game["tipoff"])
        end = start + timedelta(minutes=game["durationMin"])
        start_minutes = start.hour * 60 + start.minute
        end_minutes = start_minutes + game["durationMin"]
        return {
            "startMinutes": start_minutes,
            "endMinutes": end_minutes,
            "tipoffLabel": f"{start.hour:02d}:{start.minute:02d}",
            "endLabel": f"{end.hour:02d}:{end.minute:02d}",
            "endDateLabel": end.strftime("%m-%d"),
            "crossMidnight": end.date() != start.date(),
        }

    # ------------------------------------------------------------------ lookups
    def game(self, game_id: str) -> dict | None:
        return self._by_id.get(game_id)

    def games_on(self, date: str) -> list[dict]:
        return list(self._by_date.get(date, []))

    def scene(self, scene_id: str) -> dict | None:
        for scene in self.scenes:
            if scene["id"] == scene_id:
                return scene
        return None

    def team_names(self) -> list[str]:
        return sorted(self.teams, key=lambda name: self.teams[name]["rank"])

    def star_names(self) -> list[str]:
        names = {star["name"] for game in self.games for star in game["stars"]}
        return sorted(names)

    def summary(self) -> dict:
        counts = {status: 0 for status in STATUS_ORDER}
        for game in self.games:
            counts[game["status"]] += 1
        return {
            "games": len(self.games),
            "dates": self.dates,
            "currentDate": self.current_date,
            "timezone": self.timezone,
            "statusCounts": counts,
            "teams": len(self.teams),
            "scenes": len(self.scenes),
        }

    # ------------------------------------------------------------------ helpers
    def window_definition(self, window_key: str) -> tuple[str, int | None, int | None]:
        if window_key in TIME_WINDOWS:
            return TIME_WINDOWS[window_key]
        if window_key in VIEW_WINDOWS:
            return VIEW_WINDOWS[window_key]
        return TIME_WINDOWS["all"]

    def resolve_view(self, view: str | None, preference_window: str | None) -> dict:
        """把首页筛选选项解析成实际生效的时段；不读写任何偏好。"""

        key = view if view in VIEW_KEYS else "all"
        window_key = preference_window if key == "pref" else key
        if window_key not in TIME_WINDOWS and window_key not in VIEW_WINDOWS:
            window_key = "all"
        label, start, end = self.window_definition(window_key)
        return {
            "view": key,
            "windowKey": window_key,
            "label": label,
            "startMinutes": start,
            "endMinutes": end,
            "crossMidnight": start is not None and end is not None and end <= start,
        }

    def window_intervals(self, window_key: str) -> list[tuple[int, int]] | None:
        _, start, end = self.window_definition(window_key)
        if start is None:
            return None
        if end > start:
            return [(start, end)]
        # 跨午夜：起始到 24:00，再接次日 00:00 到结束
        return [(start, end + 24 * 60)]

    def in_window(self, game: dict, window_key: str) -> bool:
        intervals = self.window_intervals(window_key)
        if intervals is None:
            return True
        start, end = game["startMinutes"], game["endMinutes"]
        return any(start < upper and end > lower for lower, upper in intervals)

    def tipoff_in_window(self, game: dict, window_key: str) -> bool:
        """按开赛时间判定是否落在时段内（首页快捷时段用，跨午夜按区间判定）。"""

        _, start, end = self.window_definition(window_key)
        if start is None:
            return True
        moment = game["startMinutes"]
        if end > start:
            return start <= moment <= end
        return moment >= start or moment <= end

    def describe(self, game: dict) -> dict:
        """把一条比赛数据转换成前端可直接渲染的结构（不含评分）。"""
        home, away = game["home"], game["away"]
        home_team, away_team = self.teams[home], self.teams[away]
        item = {
            "id": game["id"],
            "date": game["date"],
            "home": home,
            "away": away,
            "matchup": f"{away} vs {home}",
            "status": game["status"],
            "statusLabel": STATUS_LABELS[game["status"]],
            "tipoff": game["tipoff"],
            "tipoffLabel": game["tipoffLabel"],
            "endLabel": game["endLabel"],
            "endDateLabel": game["endDateLabel"],
            "crossMidnight": game["crossMidnight"],
            "competition": game["competition"],
            "broadcast": game["broadcast"],
            "venue": game["venue"],
            "popularity": game["popularity"],
            "homeTeam": {"name": home, **home_team},
            "awayTeam": {"name": away, **away_team},
            "stars": game["stars"],
        }
        if game["status"] == "live":
            item["live"] = {
                "period": game["period"],
                "clock": game["clock"],
                "homeScore": game["homeScore"],
                "awayScore": game["awayScore"],
                "margin": abs(game["homeScore"] - game["awayScore"]),
                "momentum": game.get("momentum", "持平"),
            }
        if game["status"] == "final":
            item["finalScore"] = {"home": game["finalScore"][0], "away": game["finalScore"][1]}
        return item

    def to_json(self) -> dict:
        return {
            "summary": self.summary(),
            "teams": [
                {"name": name, **self.teams[name]} for name in self.team_names()
            ],
            "stars": self.star_names(),
            "competitions": COMPETITIONS,
            "timeWindows": [
                {"key": key, "label": label} for key, (label, _, _) in TIME_WINDOWS.items()
            ],
            "viewWindows": [dict(item) for item in VIEW_OPTIONS],
        }
