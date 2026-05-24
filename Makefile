.DEFAULT_GOAL := help
.PHONY: help logs test docker-test stop build up up-view install setup run admin view \
        platform-up platform-down platform-logs platform-build platform-shell \
        celery-worker celery-beat api-serve

help:
	@perl -nle'print $& if m{^[a-zA-Z_-]+:.*?## .*$$}' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-25s\033[0m %s\n", $$1, $$2}'

install: ## install all Python dependencies (local dev)
	pip install uv 2>/dev/null || true
	uv pip install -r requirements/local.txt

setup: install ## install deps + Playwright browsers + migrate + bootstrap CRM
	playwright install --with-deps chromium
	python manage.py migrate --no-input
	python manage.py setup_crm

run: ## run the daemon
	python manage.py rundaemon

test: ## run the test suite
	.venv/bin/pytest

admin: ## start the Django Admin web server
	@echo ""
	@echo "  Django Admin: http://localhost:8000/admin/"
	@echo "  No superuser yet? Run: python manage.py createsuperuser"
	@echo ""
	python manage.py runserver

# Docker targets
logs: ## follow the logs of the service
	docker compose -f local.yml logs -f

docker-test: ## run tests in Docker
	docker compose -f local.yml run --remove-orphans app py.test -vv -p no:cacheprovider

stop: ## stop all services defined in Docker Compose
	docker compose -f local.yml stop

build: ## build all services defined in Docker Compose
	docker compose -f local.yml build

up: ## run the defined service in Docker Compose
	docker compose -f local.yml up --build -d
	docker compose -f local.yml logs -f

up-view: ## run the defined service in Docker Compose and open vinagre
	docker compose -f local.yml up --build -d
	sleep 3
	$(MAKE) view
	docker compose -f local.yml logs -f app

view: ## open vinagre to view the app
	@sh -c 'vinagre vnc://127.0.0.1:5900 > /dev/null 2>&1 &'

# ── Multi-user platform (Postgres + Redis + Celery + DRF API) ──────────

platform-up: ## start the multi-user platform stack (Postgres+Redis+API+Celery)
	docker compose up --build -d
	docker compose logs -f

platform-down: ## stop the multi-user platform stack
	docker compose down

platform-build: ## rebuild platform images without starting
	docker compose build

platform-logs: ## tail platform service logs
	docker compose logs -f

platform-shell: ## open a Django shell in the api container
	docker compose exec api python manage.py shell

celery-worker: ## run a local Celery worker against the active settings
	.venv/bin/celery -A linkedin.celery_app worker -l info --concurrency=1

celery-beat: ## run Celery Beat locally
	.venv/bin/celery -A linkedin.celery_app beat -l info \
		--scheduler django_celery_beat.schedulers:DatabaseScheduler

api-serve: ## run the DRF API locally on :8000 (gunicorn, single worker)
	.venv/bin/gunicorn linkedin.wsgi:application --bind 0.0.0.0:8000 --workers 1 --reload
