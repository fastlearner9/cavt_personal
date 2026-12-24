.PHONY: synthetic eval test docker-up docker-down

synthetic:
	cd backend && python -m app.synthetic_corpus
	cd backend && python -m app.evaluate

eval:
	cd backend && python -m app.eval_audit && python -m app.evaluate

test:
	cd backend && python -m pytest

docker-up:
	docker compose up --build

docker-down:
	docker compose down
