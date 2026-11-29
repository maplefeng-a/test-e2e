"""实时切换建议：基于固定场景（固定时钟/比分/势头）给出可解释、可复现的结论。"""

from __future__ import annotations

import hashlib
import json

PERIOD_LABELS = {1: "第一节", 2: "第二节", 3: "第三节", 4: "第四节"}
CLUTCH_REMAINING = 300  # 末节最后 5 分钟
CLUTCH_MARGIN = 5
WATCH_MARGIN = 8


def clock_seconds(clock: str) -> int:
    minutes, seconds = clock.split(":")
    return int(minutes) * 60 + int(seconds)


def period_label(period: int) -> str:
    return PERIOD_LABELS.get(period, f"加时{max(period - 4, 1)}")


def advise(dataset, scene: dict) -> dict:
    """对单个固定场景给出建议；同样的输入永远得到同样的输出。"""

    remaining = clock_seconds(scene["clock"])
    margin = abs(scene["homeScore"] - scene["awayScore"])
    period = int(scene["period"])
    game = dataset.game(scene["gameId"])
    matchup = f"{game['away']} vs {game['home']}" if game else scene.get("gameId", "")

    clutch = period >= 4 and remaining <= CLUTCH_REMAINING and margin <= CLUTCH_MARGIN

    if clutch:
        action, action_label, confidence = "switch", "建议切换", "高"
        headline = "建议切换到本场：末节胶着，胜负未定"
        reasons = [
            f"{period_label(period)}剩 {scene['clock']}，分差 {margin} 分（{scene['homeScore']}-{scene['awayScore']}）",
            f"近 3 分钟势头在{scene['momentum']}一方，比分仍有来回",
            "末节最后 5 分钟分差 ≤5 的比赛，最后两分钟领先权易手更频繁，观赛价值最高",
        ]
    elif period >= 4 and remaining <= CLUTCH_REMAINING and margin <= WATCH_MARGIN:
        action, action_label, confidence = "switch-later", "择机切换", "中"
        headline = "可择机切换：分差仍在两回合内"
        reasons = [
            f"{period_label(period)}剩 {scene['clock']}，分差 {margin} 分，仍有两回合追分空间",
            f"当前势头：{scene['momentum']}",
            "若分差在最后 2 分钟缩小到 5 分以内，再切换过来即可",
        ]
    else:
        action, action_label, confidence = "stay", "建议继续观看", "低"
        headline = "建议继续观看当前比赛：本场暂不具备切换价值"
        if period < 4:
            reasons = [
                f"比赛还在{period_label(period)}（剩 {scene['clock']}），胜负走势尚未收敛",
                f"当前分差 {margin} 分，未达到「末节 + 最后 5 分钟 + 分差 ≤5」的切换门槛",
                f"当前势头：{scene['momentum']}",
            ]
        else:
            reasons = [
                f"{period_label(period)}剩 {scene['clock']}，分差已达 {margin} 分，胜负基本确定",
                "分差超过 8 分时，末节翻盘概率低，切换观赛性价比不高",
                f"当前势头：{scene['momentum']}",
            ]

    signature_source = {
        "sceneId": scene["id"],
        "period": period,
        "clock": scene["clock"],
        "homeScore": scene["homeScore"],
        "awayScore": scene["awayScore"],
        "momentum": scene["momentum"],
        "action": action,
    }
    signature = hashlib.sha256(
        json.dumps(signature_source, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]

    return {
        "sceneId": scene["id"],
        "label": scene["label"],
        "gameId": scene["gameId"],
        "matchup": matchup,
        "watching": scene.get("watching", ""),
        "period": period,
        "periodLabel": period_label(period),
        "clock": scene["clock"],
        "remainingSeconds": remaining,
        "homeScore": scene["homeScore"],
        "awayScore": scene["awayScore"],
        "scoreLabel": f"{scene['homeScore']}-{scene['awayScore']}",
        "margin": margin,
        "momentum": scene["momentum"],
        "clutch": clutch,
        "action": action,
        "actionLabel": action_label,
        "headline": headline,
        "reasons": reasons,
        "confidence": confidence,
        "signature": signature,
    }