"""デイリースクラムを司るスクラムマスターエージェント。

Perxona アバターが喋るテキストを生成する。
WBS の現状から日本語の自然なスクラム進行スクリプトを作る。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .wbs import Node, Wbs

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class MemberStatus:
    name: str
    in_progress: list[str] = field(default_factory=list)
    done_today: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    todo_next: list[str] = field(default_factory=list)


@dataclass
class ScrumAgenda:
    date: str
    greeting: str
    members: list[dict[str, str]]  # [{name, speech}]
    summary: str
    wbs_percent: int
    done: int
    total: int


# ---------------------------------------------------------------------------
# Core logic
# ---------------------------------------------------------------------------

def _collect_nodes(nodes: "list[Node]") -> "list[Node]":
    result: list[Any] = []
    for n in nodes:
        result.append(n)
        result.extend(_collect_nodes(n.children))
    return result


def _member_status(all_nodes: "list[Node]", today: date) -> dict[str, MemberStatus]:
    """WBS ノード一覧からメンバー別の状況を集計する。"""
    members: dict[str, MemberStatus] = {}

    for node in all_nodes:
        if not node.children and node.owner:
            # 葉ノードのみ（親は集計値）
            owner = node.owner.strip()
            if owner not in members:
                members[owner] = MemberStatus(name=owner)
            ms = members[owner]

            if node.status == "blocked":
                ms.blocked.append(node.name)
            elif node.status == "in_progress":
                ms.in_progress.append(node.name)
            elif node.status == "done":
                if node.done_on and node.done_on >= str(today):
                    ms.done_today.append(node.name)
            elif node.status == "todo":
                ms.todo_next.append(node.name)

    return members


def _member_speech(ms: MemberStatus) -> str:
    parts: list[str] = [f"{ms.name}さん、"]

    if ms.blocked:
        blocked_str = "、".join(ms.blocked[:3])
        parts.append(f"ブロック中のタスクがあります。{blocked_str}。早急に確認をお願いします。")

    if ms.in_progress:
        ip_str = "、".join(ms.in_progress[:3])
        suffix = f"など{len(ms.in_progress)}件" if len(ms.in_progress) > 3 else ""
        parts.append(f"現在進行中は{ip_str}{suffix}です。")
    else:
        parts.append("現在進行中のタスクはありません。")

    if ms.done_today:
        done_str = "、".join(ms.done_today[:2])
        parts.append(f"本日完了: {done_str}。お疲れ様でした。")

    if not ms.in_progress and ms.todo_next:
        next_str = ms.todo_next[0]
        parts.append(f"次のタスクは「{next_str}」です。着手をお願いします。")

    if not ms.in_progress and not ms.blocked and not ms.todo_next:
        parts.append("すべてのタスクが完了しています。")

    return "".join(parts)


def build_agenda(wbs: "Wbs", analysis: dict[str, Any] | None = None,
                 today: date | None = None) -> ScrumAgenda:
    """WBS とアナリシスからデイリースクラムのアジェンダを生成する。"""
    today = today or date.today()
    date_str = today.strftime("%-m月%-d日") if hasattr(today, "strftime") else str(today)

    all_nodes = _collect_nodes(wbs.nodes)
    leaves = [n for n in all_nodes if not n.children]
    total = len(leaves)

    done = sum(1 for n in leaves if n.status == "done")
    in_prog = sum(1 for n in leaves if n.status == "in_progress")
    blocked = sum(1 for n in leaves if n.status == "blocked")
    pct = round(done * 100 / total) if total else 0

    # --- 開会の挨拶 ---
    now_h = datetime.now(timezone.utc).astimezone().hour
    if now_h < 11:
        time_greeting = "おはようございます"
    elif now_h < 17:
        time_greeting = "こんにちは"
    else:
        time_greeting = "お疲れ様です"

    greeting = (
        f"{time_greeting}。{date_str}のデイリースクラムを始めます。"
        f"現在の進捗は {pct}%、完了 {done} 件、進行中 {in_prog} 件です。"
    )
    if blocked:
        greeting += f" ブロック中が {blocked} 件あります。優先して対応をお願いします。"

    # --- メンバーごとのスピーチ ---
    member_statuses = _member_status(all_nodes, today)
    members_list: list[dict[str, str]] = []
    for name in sorted(member_statuses):
        ms = member_statuses[name]
        members_list.append({"name": name, "speech": _member_speech(ms)})

    if not members_list:
        members_list.append({
            "name": "チーム",
            "speech": f"チーム全体で {in_prog} 件のタスクが進行中です。引き続きよろしくお願いします。",
        })

    # --- 締め ---
    summary_parts = [f"以上で {date_str} のデイリースクラムを終わります。"]
    if analysis:
        deadline = getattr(wbs, "deadline", None) or ""
        if deadline:
            summary_parts.append(f"全体期日は {deadline} です。")
        forecast = analysis.get("forecast") or {}
        if forecast.get("projected_finish"):
            summary_parts.append(f"予測完了日は {forecast['projected_finish']} です。")

    summary_parts.append("本日もよろしくお願いします。")
    summary = " ".join(summary_parts)

    return ScrumAgenda(
        date=str(today),
        greeting=greeting,
        members=members_list,
        summary=summary,
        wbs_percent=pct,
        done=done,
        total=total,
    )


def agenda_to_dict(agenda: ScrumAgenda) -> dict[str, Any]:
    return {
        "date": agenda.date,
        "greeting": agenda.greeting,
        "members": agenda.members,
        "summary": agenda.summary,
        "wbs_percent": agenda.wbs_percent,
        "done": agenda.done,
        "total": agenda.total,
    }
