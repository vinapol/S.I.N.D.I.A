# SINDIA — commandes courantes
# Usage : make <cible>   (depuis le dossier sindia/)

COMPOSE ?= docker compose
BACKEND  := backend
ENV_FILE := $(BACKEND)/.env

.PHONY: help up down restart ps logs logs-postgres logs-qdrant logs-neo4j \
	env reset-db shell-postgres health pull

help: ## Affiche cette aide
	@grep -E '^[a-zA-Z_-]+:.*?##' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

up: ## Démarre la stack (Postgres, Qdrant, Neo4j, Redis)
	$(COMPOSE) up -d
	@echo "→ Postgres  127.0.0.1:5433  (sindia/sindia)"
	@echo "→ Qdrant    http://127.0.0.1:6335"
	@echo "→ Neo4j     http://127.0.0.1:7474  (neo4j/sindia)"
	@echo "→ Redis     127.0.0.1:6380"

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

env: ## Copie .env.example → .env si absent
	@test -f $(ENV_FILE) || cp $(BACKEND)/.env.example $(ENV_FILE)
	@echo "→ $(ENV_FILE)"

reset-db: ## ATTENTION : efface UNIQUEMENT le volume Postgres (ré-applique schema.sql)
	@echo "Suppression du volume Postgres SINDIA…"
	$(COMPOSE) stop postgres
	$(COMPOSE) rm -f postgres
	@docker volume ls -q | grep -E 'sindia.*postgres' | xargs -r docker volume rm
	$(COMPOSE) up -d postgres
	@echo "→ Postgres recréé ; schema.sql ré-appliqué au premier init"

shell-postgres: ## psql dans Postgres SINDIA
	$(COMPOSE) exec postgres psql -U sindia -d sindia

health: ## Ping rapide des ports locaux
	@echo -n "Postgres : " && (pg_isready -h 127.0.0.1 -p 5433 -U sindia 2>/dev/null || $(COMPOSE) exec -T postgres pg_isready -U sindia) || true
	@echo -n "Qdrant   : " && curl -sf http://127.0.0.1:6335/readyz >/dev/null && echo OK || echo KO
	@echo -n "Neo4j    : " && curl -sf http://127.0.0.1:7474 >/dev/null && echo OK || echo KO
	@echo -n "Redis    : " && $(COMPOSE) exec -T redis redis-cli ping 2>/dev/null || echo KO

pull: ## Tire les images Docker
	$(COMPOSE) pull
