# SINDIA — commandes courantes
# Usage : make <cible>   (depuis le dossier sindia/)
#
# Fiabilité heap natif (whisper / piper-onnx / torch / numpy) :
# - Symptôme : `free(): corrupted unsorted chunks` puis Killed / exit 137.
# - Cause : corruption malloc dans le process uvicorn (libs C). Exception Python
#   ne catch rien — d'où TTS/STT en subprocess (voice.tts_job, tools.stt_job).
# - Toujours 1 worker uvicorn (UVICORN_WORKERS=1). Ne jamais --workers >1 avec
#   ces libs : état natif non partagé = corruption / double-free.
# - `make backend` (--reload) : si le worker meurt, le reloader peut rester
#   zombie sans écouter :8000 → pkill -f "uvicorn main:app" puis relancer,
#   ou préférer `make backend-watch` (boucle restart, sans --reload).
# - Restart policy reco : backend-watch en session longue / nuit / L2.
# - watchfiles requis pour que --reload-exclude soit effectif (sinon StatReload).

# Moteur conteneurs (I22) : noms préfixés SINDIA_* pour ne pas hériter
# d'un ENGINE/COMPOSE générique posé pour un autre outil.
# docker en priorité ; podman seulement si docker absent ou via surcharge
# explicite (SINDIA_ENGINE=podman / SINDIA_COMPOSE="podman compose").
SINDIA_ENGINE  ?= $(shell command -v docker >/dev/null 2>&1 && echo docker || echo podman)
SINDIA_COMPOSE ?= $(SINDIA_ENGINE) compose
# Alias internes (cibles Makefile) — ne pas exporter ENGINE générique.
ENGINE  := $(SINDIA_ENGINE)
COMPOSE := $(SINDIA_COMPOSE)
BACKEND  := backend
FRONTEND := frontend
MOBILE   := mobile
ENV_FILE := $(BACKEND)/.env
VENV     := .venv
PY       := $(VENV)/bin/python

# Bind local par défaut (pas d'exposition LAN). Opt-in téléphone / émulateur :
#   make backend SINDIA_BIND_LAN=1
#   make backend HOST=0.0.0.0
# (AUTH_ENABLED=1 + AUTH_BOOTSTRAP_PASSWORD ≠ change-me-now requis hors loopback)
BACKEND_HOST  ?= 127.0.0.1
BACKEND_PORT  ?= 8000
# Proxy Vite → toujours 127.0.0.1 (0.0.0.0 côté client provoque des 502 intermittents)
PROXY_BACKEND_URL ?= http://127.0.0.1:$(BACKEND_PORT)
FRONTEND_HOST ?= 127.0.0.1
FRONTEND_PORT ?= 5175
TEXT          ?= Bonjour, je suis SINDIA.
# 1 seul worker : obligatoire avec --reload ; aussi avec libs natives (TTS/STT).
UVICORN_WORKERS ?= 1

# HOST=… (raccourci) ou SINDIA_BIND_LAN=1 → écoute 0.0.0.0
ifdef HOST
  override BACKEND_HOST := $(HOST)
endif
ifeq ($(SINDIA_BIND_LAN),1)
  override BACKEND_HOST := 0.0.0.0
  override FRONTEND_HOST := 0.0.0.0
endif

# Annonce l'hôte d'écoute au backend (garde démarrage app/startup_guard.py)
export SINDIA_HOST := $(BACKEND_HOST)

# URL affichée : loopback même si bind 0.0.0.0 (0.0.0.0 n'est pas une URL client)
ifeq ($(BACKEND_HOST),0.0.0.0)
  BACKEND_URL ?= http://127.0.0.1:$(BACKEND_PORT)
else
  BACKEND_URL ?= http://$(BACKEND_HOST):$(BACKEND_PORT)
endif

# Avertissement visible si exposition LAN
define SINDIA_LAN_WARN
	@if [ "$(BACKEND_HOST)" = "0.0.0.0" ] || [ "$(BACKEND_HOST)" = "::" ]; then \
		echo ""; \
		echo "  ⚠  SINDIA écoute sur $(BACKEND_HOST) (LAN)."; \
		echo "     Auth obligatoire : AUTH_ENABLED=1 + mot de passe ≠ change-me-now."; \
		echo "     Contournement explicite (réseau de confiance) : SINDIA_ALLOW_INSECURE=1."; \
		echo ""; \
	fi
endef

.PHONY: help dev setup backend backend-watch backend-restart frontend mobile mobile-env desktop banner speak test test-fast clean-tts up down restart ps logs logs-postgres logs-qdrant logs-neo4j \
	env env-diff reset-db shell-postgres health pull stack-status ide-image ide-image-check

# Image IDE locale (Podman rootless) — aucun push registre
IDE_IMAGE_VERSION ?= 0.1.0
IDE_IMAGE_MAX_MB ?= 2500

help: ## Affiche cette aide
	@grep -E '^[a-zA-Z_-]+:.*?##' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

# Exclure data/ + artefacts — sinon le worker meurt / zombie sous --reload (Failed to fetch)
# Nécessite le paquet `watchfiles` (voir requirements.txt) ; sinon uvicorn tombe sur StatReload.
UVICORN_RELOAD_EXCLUDES := --reload-exclude 'data/*' --reload-exclude 'data/**' --reload-exclude '*.wav' --reload-exclude '*.mp3' --reload-exclude '__pycache__/*' --reload-exclude '**/__pycache__/*' --reload-exclude '*.json' --reload-exclude 'tests/*' --reload-exclude 'tests/**' --reload-delay 0.75

dev: env up ## Lance TOUT : stack + API + frontend + mobile (LAN mobile : SINDIA_BIND_LAN=1)
	$(SINDIA_LAN_WARN)
	@trap 'kill 0' EXIT INT TERM; \
	( cd $(BACKEND) && set -a && . ./.env && set +a && \
		export SINDIA_HOST=$(BACKEND_HOST) && \
		exec ../$(PY) -m uvicorn main:app --host $(BACKEND_HOST) --port $(BACKEND_PORT) --reload $(UVICORN_RELOAD_EXCLUDES) ) & \
	( cd $(FRONTEND) && exec env BACKEND_URL=$(PROXY_BACKEND_URL) \
		npm run dev -- --host $(FRONTEND_HOST) --port $(FRONTEND_PORT) --strictPort ) & \
	$(MAKE) --no-print-directory -s mobile & \
	wait

setup: ## Installe .venv, dépendances backend (dont pocket-tts) et node_modules
	@test -d $(VENV) || python3 -m venv $(VENV)
	@$(PY) -m pip install -U pip
	@$(PY) -m pip install -r $(BACKEND)/requirements.txt
	@-echo "→ Voix (optionnelle) : $(BACKEND)/requirements-voice.txt"
	@-$(PY) -m pip install -r $(BACKEND)/requirements-voice.txt
	@$(PY) -m pip install pocket-tts --extra-index-url https://download.pytorch.org/whl/cpu
	@cd $(FRONTEND) && npm install
	@cd $(MOBILE) && npm install
	@$(MAKE) -s env
	@echo "→ Prêt. Lance tout avec : make dev"

backend: ## Lance l'API seule (uvicorn --reload ; défaut 127.0.0.1 — LAN : SINDIA_BIND_LAN=1)
	@# --reload force 1 worker ; ne pas ajouter --workers ici (uvicorn refuse le combo).
	$(SINDIA_LAN_WARN)
	cd $(BACKEND) && set -a && . ./.env && set +a && \
		SINDIA_HOST=$(BACKEND_HOST) ../$(PY) -m uvicorn main:app --host $(BACKEND_HOST) --port $(BACKEND_PORT) --reload $(UVICORN_RELOAD_EXCLUDES)

backend-watch: ## API stable + auto-relance après crash natif (nuit / L2) — sans --reload, workers=$(UVICORN_WORKERS)
	UVICORN_WORKERS=$(UVICORN_WORKERS) ./scripts/backend-watch.sh

backend-restart: ## Tue uvicorn (:$(BACKEND_PORT)) pour que backend-watch recharge code + .env
	@echo "[restart] kill uvicorn / port $(BACKEND_PORT)…"
	@pkill -f "uvicorn main:app --host" >/dev/null 2>&1 || true
	@fuser -k $(BACKEND_PORT)/tcp >/dev/null 2>&1 || true
	@for i in 1 2 3 4 5 6 7 8 9 10; do \
		curl -sf --max-time 1 http://127.0.0.1:$(BACKEND_PORT)/health >/dev/null 2>&1 && echo "[restart] OK" && exit 0; \
		sleep 1; \
	done; \
	echo "[restart] pas encore up — lance \`make backend-watch\` si besoin"; exit 1

frontend: ## Lance le frontend seul (vite, défaut 127.0.0.1 — LAN : SINDIA_BIND_LAN=1)
	$(SINDIA_LAN_WARN)
	cd $(FRONTEND) && BACKEND_URL=$(PROXY_BACKEND_URL) \
		npm run dev -- --host $(FRONTEND_HOST) --port $(FRONTEND_PORT) --strictPort

desktop: ## App desktop Tauri (loopback ; Vite sur $(FRONTEND_PORT) s'il tourne déjà)
	cd $(FRONTEND) && BACKEND_URL=$(PROXY_BACKEND_URL) \
		FRONTEND_HOST=127.0.0.1 FRONTEND_PORT=$(FRONTEND_PORT) npm run desktop

mobile-env: ## Écrit EXPO_PUBLIC_API_BASE (IPv4 LAN) dans mobile/.env
	@echo "→ Mobile : l'API doit écouter le LAN — make backend SINDIA_BIND_LAN=1"
	@echo "  (AUTH_ENABLED=1 + mot de passe bootstrap non trivial)"
	@echo "  F24 : ne mets PAS EXPO_PUBLIC_AUTH_PASSWORD — saisie à l'écran LoginGate"
	./scripts/mobile-lan-env.sh

# F24 — Metro en local par défaut (bundle non exposé au Wi-Fi voisin).
# Pour LAN : make mobile-lan
mobile: ## Lance Expo en localhost (évite fuite du bundle sur le Wi-Fi)
	@echo "→ Metro localhost (F24). Pour Wi-Fi : make mobile-lan"
	cd $(MOBILE) && exec env -u CI script -qec "npx expo start --localhost" /dev/null

mobile-lan: mobile-env ## Expo --lan (prérequis : make backend SINDIA_BIND_LAN=1)
	cd $(MOBILE) && exec env -u CI script -qec "npx expo start --lan" /dev/null

speak: ## Synthétise TEXT avec Pocket TTS (make speak TEXT="...")
	@cd $(BACKEND) && ../$(PY) -c 'from voice.tts import speak; print(speak("$(TEXT)"))'

test: ## Tests backend complets, LLM requis (pytest, ≈5 min)
	cd $(BACKEND) && set -a && . ./.env && set +a && \
		PYTHONPATH=. ../$(PY) -m pytest tests/ -v

test-fast: ## Tests sans LLM (dont le moteur déterministe, < 5 s)
	cd $(BACKEND) && PYTHONPATH=. ../$(PY) -m pytest \
		tests/test_route.py tests/test_infer.py tests/test_parse_guard.py tests/test_cors.py -v

clean-tts: ## Supprime les WAV générés (backend/data/tts)
	rm -rf $(BACKEND)/data/tts && mkdir -p $(BACKEND)/data/tts
	@echo "→ WAV de synthèse supprimés"

up: ## Démarre la stack (Postgres, Qdrant, Neo4j, Redis)
	@./scripts/bind-addr-guard.sh
	@set -a; if [ -f $(ENV_FILE) ]; then . ./$(ENV_FILE); fi; set +a; \
		$(COMPOSE) up -d
	@$(MAKE) -s banner

banner: ## Affiche les adresses de démarrage
	@echo ""
	@echo "  ┌──────────────────────────────────────────────────┐"
	@echo "  │  S.I.N.D.I.A — Symbolic Inference Network        │"
	@echo "  │                Deterministic Intelligence        │"
	@echo "  └──────────────────────────────────────────────────┘"
	@echo "  S.I.N.D.I.A  →  http://127.0.0.1:$(FRONTEND_PORT)"
	@echo "  API          →  $(BACKEND_URL)   (docs : $(BACKEND_URL)/docs)"
	@echo "  Bind API     →  $(BACKEND_HOST):$(BACKEND_PORT)  (LAN : make backend SINDIA_BIND_LAN=1)"
	@LAN_API=$$(./scripts/mobile-lan-env.sh --print 2>/dev/null || true); \
	if [ -n "$$LAN_API" ]; then echo "  Mobile LAN   →  $$LAN_API  (nécessite SINDIA_BIND_LAN=1)"; \
	else echo "  Mobile LAN   →  (IPv4 LAN indisponible)"; fi
	@echo "  Postgres     →  127.0.0.1:5433  (user/mdp via POSTGRES_* / DATABASE_URL)"
	@echo "  Qdrant       →  http://127.0.0.1:6335  (clé si QDRANT_API_KEY)"
	@echo "  Neo4j        →  http://127.0.0.1:7474  (NEO4J_USER / NEO4J_PASSWORD)"
	@echo "  Redis        →  127.0.0.1:6380  (requirepass si REDIS_PASSWORD)"
	@echo "  Docker bind  →  $${SINDIA_BIND_ADDR:-127.0.0.1}  (SINDIA_BIND_ADDR pour opt-in)"
	@echo ""

down: ## Arrête la stack (garde les volumes)
	$(COMPOSE) down

restart: ## Redémarre tous les services
	$(COMPOSE) restart

ps: ## État des conteneurs
	$(COMPOSE) ps

logs: ## Logs de toute la stack (suivi)
	$(COMPOSE) logs -f

logs-postgres: ## Logs Postgres
	$(COMPOSE) logs -f postgres

logs-qdrant: ## Logs Qdrant
	$(COMPOSE) logs -f qdrant

logs-neo4j: ## Logs Neo4j
	$(COMPOSE) logs -f neo4j

env: ## Crée backend/.env depuis .env.example si absent (secrets aléatoires ; jamais d'écrasement)
	@if [ -f "$(ENV_FILE)" ]; then \
		echo "→ $(ENV_FILE) existe déjà (inchangé)"; \
	else \
		cp "$(BACKEND)/.env.example" "$(ENV_FILE)"; \
		_auth=$$(openssl rand -hex 16); \
		_redis=$$(openssl rand -hex 16); \
		_qdrant=$$(openssl rand -hex 24); \
		_pg=$$(openssl rand -hex 16); \
		_neo=$$(openssl rand -hex 16); \
		sed -i \
			-e "s/^AUTH_BOOTSTRAP_PASSWORD=.*/AUTH_BOOTSTRAP_PASSWORD=$$_auth/" \
			-e "s/^NEO4J_PASSWORD=.*/NEO4J_PASSWORD=$$_neo/" \
			-e "s|^DATABASE_URL=.*|DATABASE_URL=postgresql://sindia:$$_pg@127.0.0.1:5433/sindia|" \
			-e "s|^REDIS_URL=.*|REDIS_URL=redis://:$$_redis@127.0.0.1:6380/0|" \
			"$(ENV_FILE)"; \
		printf '\n# Secrets générés par make env (ne pas committer)\nPOSTGRES_PASSWORD=%s\nREDIS_PASSWORD=%s\nQDRANT_API_KEY=%s\n' \
			"$$_pg" "$$_redis" "$$_qdrant" >> "$(ENV_FILE)"; \
		echo "→ $(ENV_FILE) créé (AUTH_BOOTSTRAP_PASSWORD, POSTGRES_PASSWORD, NEO4J_PASSWORD, REDIS_PASSWORD, QDRANT_API_KEY aléatoires)"; \
	fi

env-diff: ## Clés de .env.example absentes de .env (noms seuls, jamais les valeurs)
	@./scripts/env-diff.sh

reset-db: ## ATTENTION : efface UNIQUEMENT le volume Postgres (ré-applique schema.sql)
	@case "$(ENGINE)" in docker|podman) ;; *) \
		echo "refuse: SINDIA_ENGINE=$(ENGINE) (attendu docker|podman)" >&2; exit 1;; esac
	@echo "Moteur: $(ENGINE) — suppression du volume Postgres SINDIA…"
	$(COMPOSE) stop postgres
	$(COMPOSE) rm -f postgres
	@$(ENGINE) volume ls -q | grep -E 'sindia.*postgres' | xargs -r $(ENGINE) volume rm
	$(COMPOSE) up -d postgres
	@echo "→ Postgres recréé ; schema.sql ré-appliqué au premier init"

stack-status: ## Diagnostic moteur ($(ENGINE)) + compose + ports + /health
	@ENGINE=$(ENGINE) COMPOSE="$(COMPOSE)" ./scripts/stack-status.sh

shell-postgres: ## psql dans Postgres SINDIA
	@set -a; if [ -f $(ENV_FILE) ]; then . ./$(ENV_FILE); fi; set +a; \
		$(COMPOSE) exec postgres psql -U "$${POSTGRES_USER:-sindia}" -d "$${POSTGRES_DB:-sindia}"

health: ## Ping rapide des ports locaux
	@set -a; if [ -f $(ENV_FILE) ]; then . ./$(ENV_FILE); fi; set +a; \
	echo -n "Postgres : " && (pg_isready -h 127.0.0.1 -p 5433 -U "$${POSTGRES_USER:-sindia}" 2>/dev/null || $(COMPOSE) exec -T postgres pg_isready -U "$${POSTGRES_USER:-sindia}") || true; \
	echo -n "Qdrant   : " && \
	  if [ -n "$${QDRANT_API_KEY:-}" ]; then \
	    curl -sf -H "api-key: $${QDRANT_API_KEY}" http://127.0.0.1:6335/readyz >/dev/null && echo OK || echo KO; \
	  else \
	    curl -sf http://127.0.0.1:6335/readyz >/dev/null && echo OK || echo KO; \
	  fi; \
	echo -n "Neo4j    : " && curl -sf http://127.0.0.1:7474 >/dev/null && echo OK || echo KO; \
	echo -n "Redis    : " && \
	  if [ -n "$${REDIS_PASSWORD:-}" ]; then \
	    $(COMPOSE) exec -T redis redis-cli -a "$${REDIS_PASSWORD}" ping 2>/dev/null || echo KO; \
	  else \
	    $(COMPOSE) exec -T redis redis-cli ping 2>/dev/null || echo KO; \
	  fi; \
	echo -n "API      : " && curl -sf http://127.0.0.1:$(BACKEND_PORT)/health >/dev/null && echo OK || echo KO

pull: ## Tire les images Docker
	$(COMPOSE) pull

ide-image: ## Construit sindia-ide-base en local (Podman rootless, ≤ IDE_IMAGE_MAX_MB Mo, aucun push)
	IDE_IMAGE_VERSION=$(IDE_IMAGE_VERSION) IDE_IMAGE_MAX_MB=$(IDE_IMAGE_MAX_MB) \
		./scripts/ide-build-image.sh

ide-image-check: ## Vérifie spec/Containerfile + taille de l'image taguée (sans rebuild)
	cd $(BACKEND) && PYTHONPATH=. ../$(PY) -m pytest tests/test_ide_image_spec.py -q --tb=short
	IDE_IMAGE_VERSION=$(IDE_IMAGE_VERSION) IDE_IMAGE_MAX_MB=$(IDE_IMAGE_MAX_MB) \
		./scripts/ide-build-image.sh --check
