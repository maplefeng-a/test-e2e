"""偏好校验与默认值。校验失败时不修改任何已保存值（原值保留）。"""

from __future__ import annotations

import re

DEFAULT_PREFERENCES = {
    "homeTeam": "",
    "starPlayer": "",
    "competition": "全部",
    "timeWindow": "all",
    "topN": 5,
    "onlyHomeTeam": False,
}

TOPN_MIN = 1
TOPN_MAX = 20
TOPN_MESSAGE = f"推荐条数必须是 {TOPN_MIN}–{TOPN_MAX} 的整数，已保留原值"
_INT_RE = re.compile(r"^[0-9]+$")


class ValidationError(ValueError):
    def __init__(self, field: str, message: str, current=None) -> None:
        super().__init__(message)
        self.field = field
        self.message = message
        self.current = current


def normalize_topn(raw) -> int:
    """严格解析推荐条数：只接受 1–20 的十进制整数串。

    说明：前后空格会被忽略；前导零（如 0005）按等值整数接受；小数、负号、
    科学计数法、非数字与超长数字串一律拒绝，不会静默截断。
    """

    if isinstance(raw, bool) or raw is None:
        raise ValidationError("topN", TOPN_MESSAGE)
    if isinstance(raw, int):
        value = raw
    else:
        text = str(raw).strip()
        if not _INT_RE.match(text):
            raise ValidationError("topN", TOPN_MESSAGE)
        if len(text.lstrip("0") or "0") > 3:
            raise ValidationError("topN", TOPN_MESSAGE)
        value = int(text)
    if value < TOPN_MIN or value > TOPN_MAX:
        raise ValidationError("topN", TOPN_MESSAGE)
    return value


def validate(payload: dict, dataset, current: dict | None = None) -> dict:
    """校验并合并请求中的偏好字段，返回完整偏好对象。"""

    base = dict(DEFAULT_PREFERENCES)
    base.update(current or {})
    merged = dict(base)
    teams = set(dataset.team_names())
    stars = set(dataset.star_names())
    competitions = set(dataset.to_json()["competitions"])
    windows = {item["key"] for item in dataset.to_json()["timeWindows"]}

    if "homeTeam" in payload:
        value = payload["homeTeam"] if payload["homeTeam"] is not None else ""
        if not isinstance(value, str) or (value and value not in teams):
            raise ValidationError("homeTeam", "主队不在合成球队列表中", base["homeTeam"])
        merged["homeTeam"] = value

    if "starPlayer" in payload:
        value = payload["starPlayer"] if payload["starPlayer"] is not None else ""
        if not isinstance(value, str) or (value and value not in stars):
            raise ValidationError("starPlayer", "球星不在合成球员列表中", base["starPlayer"])
        merged["starPlayer"] = value

    if "competition" in payload:
        value = payload["competition"]
        if value not in competitions:
            raise ValidationError("competition", "赛事类型不在可选项内", base["competition"])
        merged["competition"] = value

    if "timeWindow" in payload:
        value = payload["timeWindow"]
        if value not in windows:
            raise ValidationError("timeWindow", "常看时段不在可选项内", base["timeWindow"])
        merged["timeWindow"] = value

    if "topN" in payload:
        try:
            merged["topN"] = normalize_topn(payload["topN"])
        except ValidationError as error:
            error.current = base["topN"]
            raise

    if "onlyHomeTeam" in payload:
        merged["onlyHomeTeam"] = bool(payload["onlyHomeTeam"])

    return merged