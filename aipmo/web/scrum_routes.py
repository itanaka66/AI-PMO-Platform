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
            }

        file_path, root = wbs_view
        try:
            wbs, problems = _load(file_path)
        except WbsError:
            raise HTTPException(status_code=503, detail="WBS を読み込めません")

        today = _date.today()
        analysis = analyse(wbs, root, today, problems)
        return agenda_to_dict(build_agenda(wbs, analysis, today))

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
