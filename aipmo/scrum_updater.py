"""デイリースクラム更新パーサーと翌日アクション生成。

ANTHROPIC_API_KEY があれば claude-haiku-5-5 で解析し、なければキーワード
フォールバックで動作する（追加費用ゼロでも動く設計）。

フロー:
  1. parse_member_update(member, text, wbs) → UpdateResult（変更候補）
  2. apply_changes_to_yaml(yaml_path, changes) → change_log（YAML に書き戻す）
  3. build_next_actions(wbs, updates, today) → str（翌日アジェンダ用テキスト）
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# データクラス
# ---------------------------------------------------------------------------

@dataclass
class NodeChange:
    node_id:    str
    node_name:  str
    new_status: str
    old_status: str = ""
    note:       str = ""


@dataclass
class UpdateResult:
    member:  str
    text:    str
    changes: list[NodeChange] = field(default_factory=list)
    summary: str = ""


# ---------------------------------------------------------------------------
# YAML 書き戻し
# ---------------------------------------------------------------------------

def _flatten_dict(nodes: list[Any]) -> list[dict]:
    """WBS YAML の dict ノードツリーを平坦化する。"""
    out: list[dict] = []
    for n in (nodes or []):
        if isinstance(n, dict):
            out.append(n)
            out.extend(_flatten_dict(n.get("children") or []))
    return out


def apply_changes_to_yaml(yaml_path: Path, changes: list[NodeChange]) -> list[dict]:
    """WBS YAML のステータスを変更して書き戻す。適用した変更ログを返す。"""
    import yaml  # pyyaml（wbs.py と同じ）

    text = yaml_path.read_text(encoding="utf-8")
    data = yaml.safe_load(text)

    # 構造判別: wbs.nodes（通常）/ nodes: / 直接 list
    if isinstance(data, dict) and "wbs" in data:
        nodes_root = data["wbs"].get("nodes") or []
    elif isinstance(data, dict) and "nodes" in data:
        nodes_root = data["nodes"]
    elif isinstance(data, list):
        nodes_root = data
    else:
        logger.warning("apply_changes_to_yaml: unexpected YAML structure")
        return []

    id_map = {n["id"]: n for n in _flatten_dict(nodes_root) if n.get("id")}
    change_log: list[dict] = []

    for c in changes:
        node = id_map.get(c.node_id)
        if node is None:
            logger.warning("Node %s not found in YAML", c.node_id)
            continue
        old = str(node.get("status", "todo"))
        if old == c.new_status:
            continue
        node["status"] = c.new_status
        c.old_status = old
        change_log.append({
            "node_id":    c.node_id,
            "node_name":  c.node_name,
            "old_status": old,
            "new_status": c.new_status,
            "note":       c.note,
        })

    if change_log:
        new_text = yaml.dump(
            data, allow_unicode=True, default_flow_style=False, sort_keys=False
        )
        yaml_path.write_text(new_text, encoding="utf-8")

    return change_log


# ---------------------------------------------------------------------------
# Node ユーティリティ
# ---------------------------------------------------------------------------

def _all_nodes(roots: list[Any]) -> list[Any]:
    out: list[Any] = []
    for n in roots:
        out.append(n)
        out.extend(_all_nodes(getattr(n, "children", None) or []))
    return out


# ---------------------------------------------------------------------------
# キーワードパーサー（フォールバック）
# ---------------------------------------------------------------------------

_STATUS_KW: dict[str, list[str]] = {
    "done":        ["完了", "終了", "仕上げ", "done", "finish", "済み", "済"],
    "in_progress": ["進行中", "作業中", "着手", "取り組み", "対応中", "in_progress", "wip"],
    "blocked":     ["ブロック", "停止", "詰まっ", "問題あり", "待ち", "blocked"],
    "todo":        ["未着手", "保留", "todo"],
}


def _detect_status(text: str) -> str | None:
    for status, kws in _STATUS_KW.items():
        for kw in kws:
            if kw in text:
                return status
    return None


def _parse_keyword(member: str, text: str, wbs_roots: list[Any]) -> UpdateResult:
    all_n = _all_nodes(wbs_roots)
    member_n = [n for n in all_n if getattr(n, "owner", None) == member]
    targets = member_n or all_n

    changes: list[NodeChange] = []
    for sent in re.split(r"[。、\n,.！？]+", text):
        sent = sent.strip()
        if not sent:
            continue
        status = _detect_status(sent)
        matched = [
            n for n in targets
            if (str(getattr(n, "id", "")) and str(getattr(n, "id", "")) in sent)
            or (getattr(n, "name", "") and getattr(n, "name", "") in sent)
        ]
        if matched and status:
            n = matched[0]
            if str(getattr(n, "status", "")) != status:
                changes.append(NodeChange(
                    node_id=str(n.id),
                    node_name=str(n.name),
                    new_status=status,
                    old_status=str(getattr(n, "status", "")),
                    note=sent[:80],
                ))

    summary = f"{member}: {len(changes)} 件を更新" if changes else f"{member}: 変更なし"
    return UpdateResult(member=member, text=text, changes=changes, summary=summary)


# ---------------------------------------------------------------------------
# LLM パーサー（claude-haiku-5-5）
# ---------------------------------------------------------------------------

def _build_task_list(member: str, wbs_roots: list[Any]) -> str:
    all_n   = _all_nodes(wbs_roots)
    targets = [n for n in all_n if getattr(n, "owner", None) == member] or all_n
    return "\n".join(
        f"  id={n.id}  name={n.name}  status={n.status}"
        for n in targets[:20]
    )


def _parse_llm(member: str, text: str, wbs_roots: list[Any]) -> UpdateResult:
    import anthropic

    task_list = _build_task_list(member, wbs_roots)
    prompt = (
        f"WBS パーサーとして動作してください。\n"
        f"メンバー「{member}」のタスク:\n{task_list}\n\n"
        f"本日の報告:\n{text}\n\n"
        "タスクへの変更を JSON で返してください。\n"
        '{"changes":['
        '{"node_id":"1.1","node_name":"...","new_status":"done|in_progress|blocked|todo","note":"..."}],'
        '"summary":"要約（1文）"}\n'
        "変更なしなら changes=[]。JSON のみ返してください。"
    )
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model="claude-haiku-5-5",
        max_tokens=512,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = msg.content[0].text.strip()
    m   = re.search(r"\{.*\}", raw, re.DOTALL)
    parsed = json.loads(m.group()) if m else {"changes": [], "summary": "解析失敗"}

    changes = [
        NodeChange(
            node_id=c.get("node_id", ""),
            node_name=c.get("node_name", ""),
            new_status=c.get("new_status", ""),
            note=c.get("note", ""),
        )
        for c in parsed.get("changes", [])
        if c.get("node_id") and c.get("new_status")
    ]
    return UpdateResult(
        member=member, text=text, changes=changes,
        summary=parsed.get("summary", f"{member}: {len(changes)} 件"),
    )


def parse_member_update(member: str, text: str, wbs_roots: list[Any]) -> UpdateResult:
    """メンバーの発言を解析して変更候補リストを返す（LLM → キーワード フォールバック）。"""
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return _parse_llm(member, text, wbs_roots)
        except Exception as exc:
            logger.warning("LLM parse failed (%s), fallback to keyword", exc)
    return _parse_keyword(member, text, wbs_roots)


# ---------------------------------------------------------------------------
# 翌日アクション生成
# ---------------------------------------------------------------------------

def _next_llm(wbs_roots: list[Any], updates: list[UpdateResult], today: date) -> str:
    import anthropic

    all_n     = _all_nodes(wbs_roots)
    blocked   = [n for n in all_n if getattr(n, "status", "") == "blocked"]
    in_prog   = [n for n in all_n if getattr(n, "status", "") == "in_progress"]
    done_today = [c for u in updates for c in u.changes if c.new_status == "done"]

    done_str    = ", ".join(c.node_name for c in done_today) or "なし"
    blocked_str = ", ".join(f"{n.name}（{getattr(n, 'owner', '?')}）" for n in blocked) or "なし"
    prog_str    = ", ".join(f"{n.name}（{getattr(n, 'owner', '?')}）" for n in in_prog[:8]) or "なし"
    ctx = (
        f"日付: {today}\n"
        f"本日完了: {done_str}\n"
        f"ブロック中: {blocked_str}\n"
        f"進行中: {prog_str}\n\n"
        "明日のデイリースクラムで確認すべき事項を 3〜5 点の箇条書きにしてください（200 文字以内）。"
    )
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model="claude-haiku-5-5",
        max_tokens=256,
        messages=[{"role": "user", "content": ctx}],
    )
    return msg.content[0].text.strip()


def _next_simple(wbs_roots: list[Any], updates: list[UpdateResult]) -> str:
    all_n      = _all_nodes(wbs_roots)
    blocked    = [n for n in all_n if getattr(n, "status", "") == "blocked"]
    in_prog    = [n for n in all_n if getattr(n, "status", "") == "in_progress"]
    done_today = [c for u in updates for c in u.changes if c.new_status == "done"]

    lines: list[str] = []
    if done_today:
        lines.append("・本日完了: " + "、".join(c.node_name for c in done_today[:3]))
    if blocked:
        lines.append("・ブロック解消優先: " + "、".join(
            f"{n.name}（{getattr(n, 'owner', '担当なし')}）" for n in blocked[:3]))
    if in_prog:
        lines.append("・継続確認: " + "、".join(
            f"{n.name}（{getattr(n, 'owner', '?')}）" for n in in_prog[:5]))
    if not lines:
        lines.append("・特記事項なし。通常通り進捗確認してください。")
    return "\n".join(lines)


def build_next_actions(
    wbs_roots: list[Any],
    updates: list[UpdateResult],
    today: date,
) -> str:
    """今日の更新と WBS から明日のアクション提案を生成する（LLM → 簡易フォールバック）。"""
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return _next_llm(wbs_roots, updates, today)
        except Exception as exc:
            logger.warning("LLM next-actions failed (%s), using simple", exc)
    return _next_simple(wbs_roots, updates)
