"""Eski bir AREL Asistan sürümünü çalıştırır (`surumler.ps1` tarafından kullanılır).

    python surum_sunucu.py --surum v1 --port 8001 --kod <proje>/.surumler/v1

Sürümün kendi backend kodu yüklenir; ayarlar ortam değişkenlerinden gelir (veri kopyası, kapalı zamanlayıcı vb.
betik tarafından verilir). Arayüzü kendisi sunmayan ilk sürümde (v1: Docker'da nginx sunuyordu) derlenmiş arayüz
burada eklenir; sonraki sürümler arayüzü zaten kendileri sunar.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Eski bir AREL Asistan sürümünü çalıştırır.")
    parser.add_argument("--surum", required=True, help="sürüm etiketi (ör. v1)")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--kod", type=Path, required=True, help="sürümün çıkarıldığı klasör")
    args = parser.parse_args()

    root = args.kod.resolve()
    sys.path.insert(0, str(root / "backend"))

    import uvicorn
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    from app.main import app  # sürümün kendi kodu

    dist = (root / "frontend" / "dist").resolve()
    serves_ui = any(getattr(route, "path", None) == "/{path:path}" for route in app.routes)
    if not serves_ui and (dist / "index.html").is_file():
        if (dist / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            if path.startswith(("api/", "docs", "redoc", "openapi")):
                raise HTTPException(status_code=404)
            candidate = (dist / path).resolve()
            if path and candidate.is_file() and dist in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    print(f"{args.surum}: http://localhost:{args.port}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="info")


if __name__ == "__main__":
    main()
