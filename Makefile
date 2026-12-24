.PHONY: synthetic eval eval-audit live-eval live-load live-browser test docker-up docker-down

BACKEND_PYTHON := .venv/bin/python

synthetic:
	cd backend && $(BACKEND_PYTHON) -m app.synthetic_corpus

eval:
	cd backend && DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=false ANSWER_MODE=extractive \
		$(BACKEND_PYTHON) -m app.run_eval

eval-audit:
	cd backend && $(BACKEND_PYTHON) -m app.eval_audit

live-eval:
	cd backend && DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		$(BACKEND_PYTHON) -m app.live_evaluate

live-load:
	cd backend && DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		$(BACKEND_PYTHON) -m app.live_load_test

live-browser:
	cd backend && DEMO_MODE=false EMBEDDING_MODE=e5 \
		$(BACKEND_PYTHON) -m app.browser_smoke

test:
	cd backend && HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
		GEMINI_ENABLED=false ANSWER_MODE=extractive \
		$(BACKEND_PYTHON) -m pytest -q -rs

docker-up:
	docker compose up --build

docker-down:
	docker compose down
