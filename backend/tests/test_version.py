"""Sürüm numarası backend, arayüz ve sürüm notlarında aynı olmalı."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import __version__

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(not (ROOT / "frontend" / "src").is_dir(), reason="arayüz kodu yok (yalnızca backend imajı)")
def test_surum_numaralari_tutarli():
    version_ts = (ROOT / "frontend" / "src" / "version.ts").read_text(encoding="utf-8")
    match = re.search(r"APP_VERSION = '(v\d+)'", version_ts)
    assert match, "frontend/src/version.ts içinde APP_VERSION yok"
    assert match.group(1) == f"v{__version__.split('.')[0]}"
    assert f"version: '{match.group(1)}'" in version_ts  # arayüzdeki sürüm notlarında var
    notes = (ROOT / "SURUMLER.md").read_text(encoding="utf-8")
    assert re.search(rf"^## {match.group(1)}\b", notes, re.MULTILINE), "SURUMLER.md bu sürümü anlatmıyor"
