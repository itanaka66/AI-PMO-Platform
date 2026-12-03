"""デイリースクラム Perxona アバター用 FastAPI ルート群。

server.py の create_app() から mount_scrum_routes(app, ...) を呼ぶ。
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"


def mount_scrum_routes(
    app: FastAPI,
    wbs_view: tuple[Path, Path] | None,
    pmo_ledger: Path | None,
    open_store_fn: Any,
    release_fn: Any,
    ledger_present_fn: Any,
    decisions_key: str,
) -> None:
    """スクラムマスター関連ルートを app に登録する。"""

    # Perxona 設定は環境変数で渡す (console.perxona.ai で発行)
    _connect_key = os.environ.get("PERXONA_CONNECT_KEY", "")
    _avatar_id   = os.environ.get("PERXONA_AVATAR_ID", "")
    _scene_id    = os.environ.get("PERXONA_SCENE_ID", "")
    _voice_id    = os.environ.get("PERXONA_VOICE_ID", "")

    @app.get("/scrum")
    def scrum_page() -> FileResponse:
        """デイリースクラム用 Perxona アバター画面（Teams タブ）。"""
        return FileResponse(
            STATIC_DIR / "scrum.html",
            headers={
                "X-Frame-Options": "ALLOWALL",
                "Content-Security-Policy": (
                    "frame-ancestors 'self' "
                    "https://teams.microsoft.com "
                    "https://*.teams.microsoft.com "
                    "https://*.skype.com "
                    "https://*.microsoft.com"
                ),
            },
        )

    @app.get("/api/scrum/connect-key")
    def scrum_connect_key() -> dict[str, Any]:
        """Perxona publishable key をブラウザへ返す（キー未設定なら空文字）。"""
        return {
            "connect_key": _connect_key,
            "avatar_id":   _avatar_id,
            "scene_id":    _scene_id,
            "voice_id":    _voice_id,
        }

    def _load_scrum_plan() -> str | None:
        """前回スクラムで生成した翌日アクション提案を読む。"""
        if wbs_view is None:
            return None
        plan_file = wbs_view[0].parent / "scrum_plan.json"
        if not plan_file.exists():
            return None
        try:
            data = json.loads(plan_file.read_text(encoding="utf-8"))
            return data.get("next_actions")
        except Exception:
            return None

    @app.get("/api/scrum/agenda")
    def scrum_agenda() -> dict[str, Any]:
        """WBS 状況から本日のスクラムアジェンダを JSON で返す。"""
        from ..scrum_master import agenda_to_dict, build_agenda
        from ..wbs import WbsError, analyse
        from ..wbs import load_wbs as _load
        from datetime import date as _date

        if wbs_view is None:
            return {
                "date": str(_date.today()),
                "greeting": "WBS が設定されていないため、今日もよろしくお願いします。",
                "members": [],
                "summary": "デイリースクラムを終わります。",
                "wbs_percent": 0,
                "done": 0,
                "total": 0,
                "next_actions": None,
            }

        file_path, root = wbs_view
        try:
            wbs, problems = _load(file_path)
        except WbsError:
            raise HTTPException(status_code=503, detail="WBS を読み込めません")

        today = _date.today()
        analysis = analyse(wbs, root, today, problems)
        result = agenda_to_dict(build_agenda(wbs, analysis, today))
        result["next_actions"] = _load_scrum_plan()
        return result

    @app.post("/api/scrum/member-update")
    async def scrum_member_update(body: dict[str, Any] = {}) -> dict[str, Any]:
        """メンバーの発言テキストを解析して WBS に反映する。"""
        from ..scrum_updater import NodeChange, apply_changes_to_yaml, parse_member_update
        from ..wbs import WbsError
        from ..wbs import load_wbs as _load

        member = str(body.get("member", "")).strip()
        text   = str(body.get("text", "")).strip()

        if not text:
            return {"changes": [], "summary": f"{member}: スキップ", "applied": False}
        if wbs_view is None:
            return {"changes": [], "summary": "WBS 未設定", "applied": False}

        file_path, _root = wbs_view
        try:
            wbs, _ = _load(file_path)
        except WbsError:
            raise HTTPException(status_code=503, detail="WBS を読み込めません")

        result = parse_member_update(member, text, wbs.roots)

        change_log: list[dict] = []
        if result.changes:
            change_log = apply_changes_to_yaml(file_path, result.changes)

            # DECISIONS ログに記録
            if pmo_ledger is not None and ledger_present_fn(pmo_ledger):
                store = open_store_fn(pmo_ledger, sync=False)
                try:
                    store.side.append(decisions_key, json.dumps({
                        "at":      datetime.now(timezone.utc).isoformat(),
                        "kind":    "scrum_update",
                        "member":  member,
                        "changes": change_log,
                    }, ensure_ascii=False))
                finally:
                    release_fn(store)

        return {
            "changes": change_log,
            "summary": result.summary,
            "applied": bool(change_log),
        }

    @app.post("/api/scrum/analyze")
    async def scrum_analyze(body: dict[str, Any] = {}) -> dict[str, Any]:
        """スクラム完了後に翌日アクション提案を生成して保存する。"""
        from ..scrum_updater import NodeChange, UpdateResult, build_next_actions
        from ..wbs import WbsError
        from ..wbs import load_wbs as _load
        from datetime import date as _date

        if wbs_view is None:
            return {"next_actions": "WBS が設定されていません。", "stored": False}

        file_path, _root = wbs_view
        try:
            wbs, _ = _load(file_path)
        except WbsError:
            raise HTTPException(status_code=503, detail="WBS を読み込めません")

        today = _date.today()

        # クライアントから送られた今日の更新リストを復元
        updates: list[UpdateResult] = []
        for u in body.get("updates", []):
            changes = [
                NodeChange(
                    node_id=c.get("node_id", ""),
                    node_name=c.get("node_name", ""),
                    new_status=c.get("new_status", ""),
                    old_status=c.get("old_status", ""),
                )
                for c in u.get("changes", [])
            ]
            updates.append(UpdateResult(
                member=u.get("member", ""),
                text=u.get("text", ""),
                changes=changes,
            ))

        next_actions = build_next_actions(wbs.roots, updates, today)

        # scrum_plan.json に保存（翌日の agenda で読む）
        plan_file = file_path.parent / "scrum_plan.json"
        try:
            plan_file.write_text(
                json.dumps({"date": str(today), "next_actions": next_actions},
                           ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.warning("scrum_plan.json の書き込みに失敗: %s", exc)

        # DECISIONS ログにも記録
        if pmo_ledger is not None and ledger_present_fn(pmo_ledger):
            store = open_store_fn(pmo_ledger, sync=False)
            try:
                store.side.append(decisions_key, json.dumps({
                    "at":          datetime.now(timezone.utc).isoformat(),
                    "kind":        "daily_scrum_analysis",
                    "date":        str(today),
                    "next_actions": next_actions,
                }, ensure_ascii=False))
            finally:
                release_fn(store)

        logger.info("scrum analysis stored for %s", today)
        return {"next_actions": next_actions, "stored": True}

    @app.get("/api/scrum/schedule")
    def scrum_schedule() -> dict[str, Any]:
        """営業日カレンダーに基づくスクラム開催スケジュールを返す。"""
        from ..business_calendar import (
            format_date_ja,
            load_config,
            next_business_day,
            upcoming_scrum_dates,
        )
        from datetime import date as _date

        config_path = wbs_view[0].parent / "scrum_config.json" if wbs_view else None
        config = load_config(config_path) if config_path else dict(
            {"scrum_time": "09:00", "extra_holidays": [], "host_mode": "ai"}
        )

        today = _date.today()
        extra = config.get("extra_holidays") or []
        next_date = next_business_day(today, extra)
        upcoming = upcoming_scrum_dates(10, today, extra)

        return {
            "today": str(today),
            "next_scrum_date": str(next_date),
            "next_scrum_date_ja": format_date_ja(next_date),
            "next_scrum_time": config.get("scrum_time", "09:00"),
            "upcoming": [str(d) for d in upcoming],
            "config": config,
        }

    @app.post("/api/scrum/config")
    async def scrum_config_update(body: dict[str, Any] = {}) -> dict[str, Any]:
        """スクラム設定（開催時刻・ホストモード・追加休日）を更新する。"""
        from ..business_calendar import load_config, save_config

        if wbs_view is None:
            return {"ok": False, "detail": "WBS 未設定"}

        config_path = wbs_view[0].parent / "scrum_config.json"
        config = load_config(config_path)

        if "scrum_time" in body:
            config["scrum_time"] = str(body["scrum_time"])
        if "host_mode" in body and body["host_mode"] in ("ai", "human"):
            config["host_mode"] = body["host_mode"]
        if "extra_holidays" in body:
            config["extra_holidays"] = [str(d) for d in body.get("extra_holidays", [])]

        save_config(config_path, config)
        return {"ok": True, "config": config}

    @app.post("/api/scrum/minutes")
    async def scrum_minutes(body: dict[str, Any] = {}) -> dict[str, Any]:
        """人間 PMO 主催スクラムの議事録テキストを WBS に反映し翌日アクションを生成する。"""
        from ..scrum_updater import UpdateResult, apply_changes_to_yaml, build_next_actions, parse_member_update
        from ..wbs import WbsError
        from ..wbs import load_wbs as _load
        from datetime import date as _date

        text = str(body.get("text", "")).strip()
        date_str = str(body.get("date", str(_date.today())))

        if not text:
            return {"changes": [], "next_actions": "", "ok": False, "detail": "テキストが空です"}
        if wbs_view is None:
            return {"changes": [], "next_actions": "", "ok": False, "detail": "WBS 未設定"}

        file_path, _root = wbs_view
        try:
            wbs, _ = _load(file_path)
        except WbsError:
            raise HTTPException(status_code=503, detail="WBS を読み込めません")

        result = parse_member_update("議事録", text, wbs.roots)

        change_log: list[dict] = []
        if result.changes:
            change_log = apply_changes_to_yaml(file_path, result.changes)
            if pmo_ledger is not None and ledger_present_fn(pmo_ledger):
                store = open_store_fn(pmo_ledger, sync=False)
                try:
                    store.side.append(decisions_key, json.dumps({
                        "at":      datetime.now(timezone.utc).isoformat(),
                        "kind":    "human_scrum_minutes",
                        "date":    date_str,
                        "changes": change_log,
                    }, ensure_ascii=False))
                finally:
                    release_fn(store)

        wbs2, _ = _load(file_path)
        today_updates = [UpdateResult(member="議事録", text=text, changes=result.changes)]
        next_actions = build_next_actions(wbs2.roots, today_updates, _date.today())

        plan_file = file_path.parent / "scrum_plan.json"
        try:
            plan_file.write_text(
                json.dumps({"date": date_str, "next_actions": next_actions},
                           ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.warning("scrum_plan.json 書き込み失敗: %s", exc)

        return {
            "changes":      change_log,
            "next_actions": next_actions,
            "summary":      result.summary,
            "ok":           True,
        }

    @app.post("/api/scrum/complete")
    def scrum_complete(body: dict[str, Any] = {}) -> dict[str, Any]:
        """デイリースクラム完了を DECISIONS ログに記録する。"""
        if pmo_ledger is not None and ledger_present_fn(pmo_ledger):
            store = open_store_fn(pmo_ledger, sync=False)
            try:
                store.side.append(decisions_key, json.dumps(
                    {"at": datetime.now(timezone.utc).isoformat(),
                     "kind": "daily_scrum_completed",
                     "date": body.get("date", str(datetime.now(timezone.utc).date()))},
                    ensure_ascii=False))
            finally:
                release_fn(store)
        logger.info("daily scrum completed for %s", body.get("date", "-"))
        return {"ok": True}
