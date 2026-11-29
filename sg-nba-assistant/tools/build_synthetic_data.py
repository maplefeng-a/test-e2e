"""生成观赛助手使用的合成赛程与实时场景数据。

所有数据均为固定值，不依赖任何真实赛事服务、网络请求或外部凭据。
重新生成：python3 tools/build_synthetic_data.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

TIMEZONE = "Asia/Shanghai"
CURRENT_DATE = "2026-11-29"

# 16 支虚构球队：rank 为实力排名，winPct 为赛季胜率，streak 为正数表示连胜、负数表示连败。
TEAMS = {
    "北城飞鸟": {"rank": 1, "winPct": 0.75, "streak": 6, "conference": "东部"},
    "高原飞驰": {"rank": 2, "winPct": 0.69, "streak": 2, "conference": "西部"},
    "晨岛星群": {"rank": 3, "winPct": 0.63, "streak": -1, "conference": "东部"},
    "金湾船队": {"rank": 4, "winPct": 0.60, "streak": 1, "conference": "西部"},
    "西岭剑鱼": {"rank": 5, "winPct": 0.56, "streak": 2, "conference": "东部"},
    "银湖翼阵": {"rank": 6, "winPct": 0.53, "streak": 5, "conference": "西部"},
    "东港长鲸": {"rank": 7, "winPct": 0.52, "streak": 1, "conference": "东部"},
    "石桥先锋": {"rank": 8, "winPct": 0.49, "streak": 3, "conference": "西部"},
    "南岸风暴": {"rank": 9, "winPct": 0.47, "streak": -2, "conference": "东部"},
    "松林火箭": {"rank": 10, "winPct": 0.45, "streak": 1, "conference": "西部"},
    "雾城闪电": {"rank": 11, "winPct": 0.43, "streak": 1, "conference": "东部"},
    "河谷快车": {"rank": 12, "winPct": 0.41, "streak": -3, "conference": "西部"},
    "海角极光": {"rank": 13, "winPct": 0.39, "streak": 1, "conference": "东部"},
    "云岭雪豹": {"rank": 14, "winPct": 0.37, "streak": -1, "conference": "西部"},
    "港湾巨浪": {"rank": 15, "winPct": 0.35, "streak": 2, "conference": "东部"},
    "白沙旋风": {"rank": 16, "winPct": 0.32, "streak": -4, "conference": "西部"},
}

# 球队的当家球星（合成人物），status 表示该场比赛是否出战。
STARS = {
    "北城飞鸟": "林北",
    "高原飞驰": "陈江",
    "晨岛星群": "周野",
    "金湾船队": "吴岚",
    "西岭剑鱼": "赵海",
    "银湖翼阵": "沈舟",
    "东港长鲸": "韩野",
    "石桥先锋": "李桥",
    "南岸风暴": "郑南",
    "松林火箭": "冯松",
    "雾城闪电": "罗雾",
    "河谷快车": "唐河",
    "海角极光": "白极",
    "云岭雪豹": "陆云",
    "港湾巨浪": "陈港",
    "白沙旋风": "沙白",
}

# (id 后缀, 日期, 开赛时间, 主队, 客队, 状态, 关注度, 赛事类型, 转播, 球星出战?, 余下字段)
GAMES = [
    # 2026-11-28 已结束
    ("20261128-01", "2026-11-28", "19:30", "北城飞鸟", "港湾巨浪", "final", 92, "常规赛", "全美直播", {"北城飞鸟": True, "港湾巨浪": False},
     {"finalScore": [112, 108]}),
    ("20261128-02", "2026-11-28", "20:00", "云岭雪豹", "南岸风暴", "final", 66, "常规赛", "地方台", {"云岭雪豹": True, "南岸风暴": True},
     {"finalScore": [98, 101]}),
    ("20261128-03", "2026-11-28", "22:30", "海角极光", "松林火箭", "final", 74, "常规赛", "地方台", {"海角极光": True, "松林火箭": False},
     {"finalScore": [90, 120]}),
    # 2026-11-29 当天：2 场进行中 + 5 场未开始 + 1 场已结束
    ("20261129-01", "2026-11-29", "09:30", "石桥先锋", "金湾船队", "scheduled", 63, "常规赛", "地方台", {"石桥先锋": True, "金湾船队": True}, {}),
    ("20261129-02", "2026-11-29", "10:30", "松林火箭", "港湾巨浪", "final", 50, "常规赛", "地方台", {"松林火箭": False, "港湾巨浪": False},
     {"finalScore": [105, 99]}),
    ("20261129-03", "2026-11-29", "18:00", "西岭剑鱼", "东港长鲸", "live", 85, "常规赛", "全美直播", {"西岭剑鱼": True, "东港长鲸": False},
     {"period": 4, "clock": "02:15", "homeScore": 101, "awayScore": 98, "momentum": "主队"}),
    ("20261129-04", "2026-11-29", "19:00", "晨岛星群", "高原飞驰", "live", 88, "常规赛", "全美直播", {"晨岛星群": True, "高原飞驰": True},
     {"period": 3, "clock": "07:40", "homeScore": 78, "awayScore": 74, "momentum": "客队"}),
    ("20261129-05", "2026-11-29", "19:30", "北城飞鸟", "云岭雪豹", "scheduled", 86, "常规赛", "全美直播", {"北城飞鸟": True, "云岭雪豹": True}, {}),
    ("20261129-06", "2026-11-29", "20:30", "河谷快车", "雾城闪电", "scheduled", 41, "常规赛", "地方台", {"河谷快车": False, "雾城闪电": True}, {}),
    ("20261129-07", "2026-11-29", "21:00", "南岸风暴", "海角极光", "scheduled", 55, "常规赛", "地方台", {"南岸风暴": True, "海角极光": True}, {}),
    ("20261129-08", "2026-11-29", "23:30", "银湖翼阵", "白沙旋风", "scheduled", 78, "常规赛", "全美直播", {"银湖翼阵": True, "白沙旋风": True}, {}),
    # 2026-11-30：覆盖四个可解释因素各自独立的用例
    ("20261130-01", "2026-11-30", "20:00", "晨岛星群", "高原飞驰", "scheduled", 70, "常规赛", "全美直播", {"晨岛星群": False, "高原飞驰": False}, {}),
    ("20261130-02", "2026-11-30", "20:30", "南岸风暴", "雾城闪电", "scheduled", 52, "常规赛", "地方台", {"南岸风暴": False, "雾城闪电": False}, {}),
    ("20261130-03", "2026-11-30", "21:00", "河谷快车", "白沙旋风", "scheduled", 54, "常规赛", "地方台", {"河谷快车": True, "白沙旋风": False}, {}),
    ("20261130-04", "2026-11-30", "21:30", "石桥先锋", "云岭雪豹", "scheduled", 52, "常规赛", "地方台", {"石桥先锋": False, "云岭雪豹": False}, {}),
    ("20261130-05", "2026-11-30", "22:30", "金湾船队", "雾城闪电", "scheduled", 80, "季中锦标赛", "全美直播", {"金湾船队": True, "雾城闪电": False}, {}),
    ("20261130-06", "2026-11-30", "23:15", "松林火箭", "北城飞鸟", "scheduled", 76, "常规赛", "全美直播", {"松林火箭": False, "北城飞鸟": True}, {}),
    # 2026-12-01
    ("20261201-01", "2026-12-01", "11:00", "云岭雪豹", "港湾巨浪", "scheduled", 58, "常规赛", "地方台", {"云岭雪豹": True, "港湾巨浪": False}, {}),
    ("20261201-02", "2026-12-01", "11:15", "海角极光", "南岸风暴", "scheduled", 61, "常规赛", "地方台", {"海角极光": True, "南岸风暴": True}, {}),
    ("20261201-03", "2026-12-01", "19:30", "白沙旋风", "雾城闪电", "scheduled", 44, "常规赛", "地方台", {"白沙旋风": False, "雾城闪电": True}, {}),
    ("20261201-04", "2026-12-01", "20:30", "东港长鲸", "晨岛星群", "scheduled", 72, "季中锦标赛", "全美直播", {"东港长鲸": True, "晨岛星群": True}, {}),
    ("20261201-05", "2026-12-01", "22:00", "西岭剑鱼", "高原飞驰", "scheduled", 83, "常规赛", "全美直播", {"西岭剑鱼": True, "高原飞驰": True}, {}),
    # 2026-12-02：当天仅 3 场，用于验证「推荐不足按实际匹配展示」
    ("20261202-01", "2026-12-02", "20:00", "北城飞鸟", "东港长鲸", "scheduled", 90, "常规赛", "全美直播", {"北城飞鸟": True, "东港长鲸": True}, {}),
    ("20261202-02", "2026-12-02", "21:00", "石桥先锋", "海角极光", "scheduled", 48, "常规赛", "地方台", {"石桥先锋": True, "海角极光": False}, {}),
    ("20261202-03", "2026-12-02", "22:40", "云岭雪豹", "白沙旋风", "scheduled", 44, "常规赛", "地方台", {"云岭雪豹": False, "白沙旋风": False}, {}),
]

DURATION_MIN = 130

SCENES = [
    {
        "id": "clutch-q4",
        "label": "末节胶着 · 第四节 02:15 · 101-98",
        "gameId": "20261129-03",
        "period": 4,
        "clock": "02:15",
        "homeScore": 101,
        "awayScore": 98,
        "momentum": "主队",
        "watching": "松林火箭 vs 港湾巨浪（已结束回放）",
    },
    {
        "id": "clutch-q4-tie",
        "label": "末节平分 · 第四节 04:30 · 92-92",
        "gameId": "20261129-04",
        "period": 4,
        "clock": "04:30",
        "homeScore": 92,
        "awayScore": 92,
        "momentum": "客队",
        "watching": "南岸风暴 vs 海角极光（未开始）",
    },
    {
        "id": "blowout-q3",
        "label": "第三节拉开 · 第三节 04:40 · 88-64",
        "gameId": "20261129-07",
        "period": 3,
        "clock": "04:40",
        "homeScore": 88,
        "awayScore": 64,
        "momentum": "主队",
        "watching": "银湖翼阵 vs 白沙旋风（未开始）",
    },
    {
        "id": "early-q2",
        "label": "次节常规 · 第二节 03:10 · 48-45",
        "gameId": "20261129-01",
        "period": 2,
        "clock": "03:10",
        "homeScore": 48,
        "awayScore": 45,
        "momentum": "主队",
        "watching": "北城飞鸟 vs 云岭雪豹（未开始）",
    },
]


def build() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "teams.json").write_text(
        json.dumps(TEAMS, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    games = []
    for gid, date, clock, home, away, status, popularity, competition, broadcast, stars, extra in GAMES:
        hh, mm = clock.split(":")
        game = {
            "id": f"g-{gid}",
            "date": date,
            "home": home,
            "away": away,
            "tipoff": f"{date}T{hh}:{mm}:00+08:00",
            "durationMin": DURATION_MIN,
            "status": status,
            "competition": competition,
            "broadcast": broadcast,
            "venue": f"{home}中心球馆",
            "popularity": popularity,
            "stars": [
                {"name": STARS[home], "team": home, "status": "出战" if stars.get(home) else "轮休"},
                {"name": STARS[away], "team": away, "status": "出战" if stars.get(away) else "轮休"},
            ],
        }
        game.update(extra)
        games.append(game)

    payload = {
        "timezone": TIMEZONE,
        "currentDate": CURRENT_DATE,
        "generatedBy": "tools/build_synthetic_data.py",
        "durationMin": DURATION_MIN,
        "games": games,
    }
    (DATA / "games.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (DATA / "live-scenes.json").write_text(
        json.dumps(SCENES, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"games={len(games)} dates={sorted({g['date'] for g in games})} scenes={len(SCENES)}")


if __name__ == "__main__":
    build()