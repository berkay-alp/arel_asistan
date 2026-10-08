# AREL Asistan — sık kullanılan komutlar (Linux / macOS / WSL / Git Bash + make).
# Windows PowerShell için aynı komutlar: .\scripts\tasks.ps1 <komut>
#
#   make install      bağımlılıkları kurar (.venv + npm)
#   make dev          backend (8000) + frontend (5173) geliştirme sunucuları
#   make crawl        tam tarama (KATMAN=1|2|3|4|all) — API açıksa API üzerinden
#   make eval         değerlendirme (retrieval + deneyler);  make eval-ragas  RAGAS dahil
#   make test         pytest
#   make docker-up    docker compose up --build

SHELL := /bin/bash
KATMAN ?= all
API ?= http://localhost:8000
COMPOSE ?= docker compose

# Sanal ortamdaki Python (Windows: .venv/Scripts, Linux/macOS: .venv/bin), yoksa sistem python'u
PY ?= $(abspath $(firstword $(wildcard .venv/bin/python .venv/Scripts/python.exe) python3))
ADMIN_TOKEN ?= $(shell grep -E '^ADMIN_TOKEN=' .env 2>/dev/null | cut -d= -f2-)

.DEFAULT_GOAL := help
.PHONY: help venv install dev backend frontend crawl crawl-cli reprocess status simulate eval eval-ragas test \
        build-frontend docker-up docker-down docker-logs models purge

help: ## Komutları listeler
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

venv: ## Python sanal ortamını oluşturur
	test -d .venv || python3 -m venv .venv

install: venv ## Backend ve frontend bağımlılıklarını kurar (torch: CPU tekerleği)
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.11.0
	$(PY) -m pip install -r backend/requirements.txt
	cd frontend && npm install

backend: ## Yalnızca backend'i geliştirme modunda başlatır (http://localhost:8000)
	cd backend && $(PY) -m uvicorn app.main:app --reload --port 8000

frontend: ## Yalnızca frontend'i geliştirme modunda başlatır (http://localhost:5173)
	cd frontend && npm run dev

dev: ## Backend ve frontend'i birlikte başlatır (Ctrl+C ikisini de durdurur)
	@trap 'kill 0' EXIT; \
	(cd backend && $(PY) -m uvicorn app.main:app --reload --port 8000) & \
	(cd frontend && npm run dev) & \
	wait

crawl: ## Tarama başlatır: make crawl KATMAN=1 (API açıksa API üzerinden, değilse komut satırından)
	@if curl -fs $(API)/health >/dev/null 2>&1; then \
		echo "API üzerinden tarama başlatılıyor (katman=$(KATMAN))"; \
		curl -fsS -X POST -H "Authorization: Bearer $(ADMIN_TOKEN)" -H "Content-Type: application/json" \
			-d '{"katman":"$(KATMAN)"}' $(API)/api/admin/crawl; echo; \
	else \
		cd backend && $(PY) -m app.cli crawl --katman $(KATMAN); \
	fi

crawl-cli: ## Taramayı doğrudan komut satırından çalıştırır (API kapalıyken)
	cd backend && $(PY) -m app.cli crawl --katman $(KATMAN)

reprocess: ## Ham dosyalardan ağsız yeniden işler (çıkarıcı/parçalayıcı değiştiğinde)
	cd backend && $(PY) -m app.cli reprocess --katman $(KATMAN)

status: ## İndeks özetini gösterir
	cd backend && $(PY) -m app.cli status

simulate: ## Değişiklik simülasyonu: make simulate DOC=5 (geri almak için REVERT=1)
	cd backend && $(PY) -m app.cli simulate-change --document-id $(DOC) $(if $(REVERT),--revert,)

purge: ## WAF/CAPTCHA içerikli ve hatalı belgeleri indeksten siler
	cd backend && $(PY) -m app.cli purge-invalid --errors

models: ## Embedding ve reranker modellerini önceden indirir
	cd backend && $(PY) -m app.cli download-models

eval: ## Değerlendirme: retrieval metrikleri, reddetme ve karşılaştırmalı deneyler
	cd backend && $(PY) eval/run_eval.py

eval-ragas: ## Değerlendirme + LLM cevapları + RAGAS metrikleri
	cd backend && $(PY) eval/run_eval.py --ragas

test: ## Testleri çalıştırır (internet gerekmez)
	cd backend && $(PY) -m pytest

build-frontend: ## Frontend üretim derlemesi
	cd frontend && npm run build

docker-up: ## Docker ile tüm sistemi başlatır (http://localhost:8080)
	$(COMPOSE) up --build -d
	@echo "Arayüz: http://localhost:8080  ·  API: http://localhost:8000/docs"

docker-down: ## Docker servislerini durdurur
	$(COMPOSE) down

docker-logs: ## Backend loglarını izler
	$(COMPOSE) logs -f backend
