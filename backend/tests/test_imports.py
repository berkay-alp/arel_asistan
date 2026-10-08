"""Uygulama modülleri temiz bir Python sürecinde her sırayla içe aktarılabilmeli (döngüsel içe aktarma olmamalı).

Testler modülleri hep aynı sırayla yüklediği için döngüsel bir içe aktarma test sürecinde görünmeyip yalnızca
`uvicorn app.main:app` ile açılışta ortaya çıkabilir; bu test giriş noktalarını ayrı süreçlerde dener.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("module", ["app.main", "app.security", "app.analytics", "app.changes", "app.cli"])
def test_modul_temiz_surecte_yuklenir(module):
    result = subprocess.run([sys.executable, "-c", f"import {module}"], cwd=BACKEND_DIR, capture_output=True,
                            text=True, timeout=120, env={**os.environ, "PYTHONUTF8": "1"})
    assert result.returncode == 0, result.stderr[-2000:]
