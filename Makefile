.PHONY: synthetic eval test docker-up docker-down

synthetic:
	cd backend && python -m app.synthetic_corpus
	cd backend && python -m app.evaluate

eval:
	cd backend && python -m app.eval_audit && python -m app.evaluate

live-eval:
	cd backend && DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		.venv/bin/python -m app.live_evaluate

live-load:
	cd backend && DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		.venv/bin/python -m app.live_load_test

live-browser:
	cd backend && DEMO_MODE=false EMBEDDING_MODE=e5 \
		.venv/bin/python -m app.browser_smoke

test:
	cd backend && python -m pytest

docker-up:
	docker compose up --build

docker-down:
	docker compose down
