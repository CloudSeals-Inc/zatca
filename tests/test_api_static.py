"""Static control-room packaging tests.

The browser application is part of the Python/Lambda artifact. These tests pin
the same-origin asset contract so a successful frontend build cannot be omitted
from a deployment unnoticed.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from zatca_assurance.api.main import STATIC_DIR, app, index  # noqa: E402


def test_control_room_and_hashed_assets_are_served() -> None:
    response = index()
    html = Path(response.path).read_text(encoding="utf-8")
    assert "ZATCA Submission Assurance" in html

    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)
    assert assets, "the production HTML must reference hashed frontend assets"
    for asset in assets:
        built_asset = STATIC_DIR / asset.removeprefix("/")
        assert built_asset.is_file()
        assert built_asset.stat().st_size > 0

    assert any(route.name == "frontend-assets" for route in app.routes)
