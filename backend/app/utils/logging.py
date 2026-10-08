"""Yapılandırılmış (JSON) loglama.

Her log satırı tek bir JSON nesnesidir; `logger.info("...", extra={"url": u})` ile
verilen ek alanlar da JSON'a eklenir. Böylece loglar kolayca filtrelenebilir
(ör. `jq 'select(.status >= 400)'`).
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone

_STANDARD_ATTRS = set(vars(logging.LogRecord("", 0, "", 0, "", (), None))) | {"message", "asctime", "taskName"}


class JsonFormatter(logging.Formatter):
    """Log kayıtlarını tek satırlık JSON'a çevirir."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


class ConsoleFormatter(logging.Formatter):
    """Geliştirme için okunabilir tek satır biçimi (ek alanlar sonda gösterilir)."""

    def format(self, record: logging.LogRecord) -> str:
        base = f"{datetime.fromtimestamp(record.created):%H:%M:%S} {record.levelname:<7} {record.name}: {record.getMessage()}"
        extras = {k: v for k, v in record.__dict__.items() if k not in _STANDARD_ATTRS and not k.startswith("_")}
        if extras:
            base += "  " + " ".join(f"{k}={v}" for k, v in extras.items())
        if record.exc_info:
            base += "\n" + self.formatException(record.exc_info)
        return base


def setup_logging(level: str = "INFO", json_logs: bool = True) -> None:
    """Kök logger'ı (ve uvicorn logger'larını) yapılandırır."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter() if json_logs else ConsoleFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers[:] = []
        lg.propagate = True
    # Gürültülü üçüncü parti logger'ları sustur.
    for name in ("httpx", "httpcore", "chromadb", "sentence_transformers", "urllib3",
                 "pdfminer", "trafilatura", "apscheduler.executors.default", "huggingface_hub",
                 "langchain", "google_genai", "openai", "anthropic", "filelock", "PIL"):
        logging.getLogger(name).setLevel(logging.WARNING)
