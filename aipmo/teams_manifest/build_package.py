#!/usr/bin/env python3
"""Teams アプリパッケージ（ZIP）を生成するビルドスクリプト。

使い方:
    python build_package.py --host aipmo.example.com
    python build_package.py --host https://xxxx.ngrok.io --out my-scrum.zip
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).parent


def _png(width: int, height: int, r: int, g: int, b: int) -> bytes:
    """最小構成のソリッドカラー PNG を生成する（依存なし）。"""

    def chunk(name: bytes, data: bytes) -> bytes:
        body = name + data
        crc = struct.pack(">I", zlib.crc32(body) & 0xFFFF_FFFF)
        return struct.pack(">I", len(data)) + body + crc

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    row = b"\x00" + bytes([r, g, b] * width)
    idat = chunk(b"IDAT", zlib.compress(row * height, 9))
    iend = chunk(b"IEND", b"")
    return sig + ihdr + idat + iend


def build(host: str, out: Path) -> None:
    # ホスト正規化: スキームを除いたホスト名のみ（manifest の validDomains 用）
    host_no_scheme = host.removeprefix("https://").removeprefix("http://").rstrip("/")
    base_url = f"https://{host_no_scheme}"

    # manifest.json を読み込んでホスト名を置換
    template = (HERE / "manifest.json").read_text(encoding="utf-8")
    manifest_str = template.replace("YOUR_AIPMO_HOST", host_no_scheme)
    manifest = json.loads(manifest_str)

    # contentUrl / websiteUrl をフルURLに更新
    for tab in manifest.get("staticTabs", []):
        for key in ("contentUrl", "websiteUrl"):
            if key in tab:
                tab[key] = tab[key].replace(f"https://{host_no_scheme}", base_url)
    for key in ("websiteUrl", "privacyUrl", "termsOfUseUrl"):
        if key in manifest.get("developer", {}):
            manifest["developer"][key] = manifest["developer"][key].replace(
                f"https://{host_no_scheme}", base_url
            )

    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")

    # アイコン生成 (Teams purple: #6264A7 = 98,100,167 / white: 255,255,255)
    color_png   = _png(192, 192, 98, 100, 167)   # color.png  192×192
    outline_png = _png( 32,  32, 255, 255, 255)   # outline.png 32×32 (白)

    # ZIP 作成
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", manifest_bytes)
        zf.writestr("color.png",     color_png)
        zf.writestr("outline.png",   outline_png)

    print(f"✅ Teams パッケージを生成しました: {out}")
    print(f"   ホスト  : {base_url}")
    print(f"   アプリID: {manifest['id']}")
    print()
    print("次のステップ:")
    print("  1. Teams 管理センター (admin.teams.microsoft.com) → アプリの管理 → アップロード")
    print("     または Teams クライアント → アプリ → カスタムアプリをアップロード")
    print(f"  2. {out} をアップロードする")
    print("  3. サーバー側の環境変数を設定する:")
    print("     PERXONA_CONNECT_KEY=pk_...")
    print("     PERXONA_AVATAR_ID=avt_...")
    print("     PERXONA_SCENE_ID=scn_...")
    print("     PERXONA_VOICE_ID=vce_...")


def main() -> None:
    ap = argparse.ArgumentParser(description="Teams アプリパッケージを生成")
    ap.add_argument("--host", required=True,
                    help="AI PMO サーバーのホスト名または URL (例: aipmo.example.com)")
    ap.add_argument("--out", default="aipmo-scrum.zip",
                    help="出力 ZIP ファイル名 (デフォルト: aipmo-scrum.zip)")
    args = ap.parse_args()
    build(args.host, Path(args.out))


if __name__ == "__main__":
    main()
