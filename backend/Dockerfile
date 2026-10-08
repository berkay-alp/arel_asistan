# AREL Asistan — backend (FastAPI + RAG)
#
# Varsayılan imaj CPU'da çalışır (taşınabilir, küçük). NVIDIA GPU ile çalıştırmak için
# docker-compose.gpu.yml dosyasına bakın (TORCH_VARIANT=cu128).
FROM python:3.11-slim

ARG TORCH_VARIANT=cpu
ARG TORCH_VERSION=2.11.0

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/app/data \
    HF_HOME=/app/data/hf_cache \
    ANONYMIZED_TELEMETRY=False

# Tesseract + Türkçe dil paketi: metin katmanı olmayan (taranmış) PDF'ler için OCR yedeği
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-tur curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Önce torch (CPU tekerleği CUDA sürümünden çok daha küçüktür), sonra diğer bağımlılıklar
RUN pip install --index-url https://download.pytorch.org/whl/${TORCH_VARIANT} "torch==${TORCH_VERSION}"
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=5 \
    CMD curl -fs http://localhost:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
