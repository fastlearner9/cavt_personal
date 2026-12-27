.PHONY: synthetic import import-remove doctor sample-files eval eval-check eval-legacy eval-audit eval-phase3 retrieval-eval retrieval-corpus retrieval-corpus-eval browser-test load-test bootstrap-test live-eval live-load live-browser test demo docker-up docker-down

BACKEND_PYTHON := .venv/bin/python

synthetic:
	cd backend && $(BACKEND_PYTHON) -m app.synthetic_corpus

import:
	@test -n "$(DIR)" || (echo "Usage: make import DIR=incoming [ARGS=--dry-run]"; exit 2)
	cd backend && CAVT_DATASET=imported HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
		GEMINI_ENABLED=false ANSWER_MODE=extractive \
		$(BACKEND_PYTHON) -m app.folder_import "$(abspath $(DIR))" $(ARGS)

import-remove:
	cd backend && CAVT_DATASET=imported \
		$(BACKEND_PYTHON) -m app.folder_import --remove --confirm

sample-files:
	cd backend && $(BACKEND_PYTHON) -m app.sample_files

doctor:
	cd backend && $(BACKEND_PYTHON) -m app.doctor

eval:
	cd backend && CAVT_DATASET=synthetic DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=false ANSWER_MODE=extractive \
		$(BACKEND_PYTHON) -m app.run_eval \
		--questions eval/questions_judging_v1.jsonl --judging-split tune

eval-check:
	cd backend && CAVT_DATASET=synthetic DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=false ANSWER_MODE=extractive \
		$(BACKEND_PYTHON) -m app.run_eval \
		--questions eval/questions_judging_v1.jsonl --judging-split check

eval-legacy eval-phase3:
	cd backend && CAVT_DATASET=synthetic DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=false ANSWER_MODE=extractive \
		$(BACKEND_PYTHON) -m app.run_eval --questions eval/questions_phase3.jsonl

eval-audit:
	cd backend && $(BACKEND_PYTHON) -m app.eval_audit

retrieval-eval:
	$(MAKE) import DIR=incoming/incoming-test
	cd backend && CAVT_DATASET=synthetic DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=$(if $(filter translation,$(RETRIEVAL_SETUP)),true,false) \
		ANSWER_MODE=extractive CROSS_LANGUAGE_SEARCH_ENABLED=$(if $(filter translation,$(RETRIEVAL_SETUP)),true,false) \
		$(BACKEND_PYTHON) -m app.retrieval_evaluate \
		--setup $(if $(RETRIEVAL_SETUP),$(RETRIEVAL_SETUP),current) \
		--split $(if $(RETRIEVAL_SPLIT),$(RETRIEVAL_SPLIT),tuning)

retrieval-corpus:
	cd backend && $(BACKEND_PYTHON) -m app.retrieval_corpus_v3

retrieval-corpus-eval:
	cd backend && CAVT_DATASET=synthetic DEMO_MODE=false EMBEDDING_MODE=e5 \
		HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=false \
		IMPORTED_DATA_EXTERNAL_PROCESSING_APPROVED=false ANSWER_MODE=extractive \
		$(BACKEND_PYTHON) -m app.retrieval_corpus_v3_evaluate \
		--setup $(if $(RETRIEVAL_CORPUS_SETUP),$(RETRIEVAL_CORPUS_SETUP),current)

browser-test:
	cd backend && CAVT_DATASET=synthetic DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=false ANSWER_MODE=extractive \
		$(BACKEND_PYTHON) -m app.run_eval --browser-smoke

load-test:
	cd backend && CAVT_DATASET=synthetic DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=false ANSWER_MODE=extractive \
		$(BACKEND_PYTHON) -m app.run_eval --load-test

bootstrap-test:
	cd backend && CAVT_DATASET=synthetic DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=false ANSWER_MODE=extractive \
		BOOTSTRAP_SYNTHETIC_DATA=true $(BACKEND_PYTHON) -m app.run_eval \
		--bootstrap-test

live-eval:
	cd backend && CAVT_DATASET=synthetic DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		$(BACKEND_PYTHON) -m app.live_evaluate

live-load:
	cd backend && CAVT_DATASET=synthetic DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
		$(BACKEND_PYTHON) -m app.live_load_test

live-browser:
	cd backend && CAVT_DATASET=synthetic DEMO_MODE=false EMBEDDING_MODE=e5 \
		$(BACKEND_PYTHON) -m app.browser_smoke

test:
	cd backend && CAVT_DATASET=synthetic HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
		GEMINI_ENABLED=false ANSWER_MODE=extractive \
		$(BACKEND_PYTHON) -m pytest -q -rs \
		--ignore=tests/test_holdout_evaluate.py

demo:
	docker compose up --build -d
	@ready=0; for attempt in $$(seq 1 90); do \
		if curl --silent --fail http://127.0.0.1:8000/api/ready | grep -q '"ready":true'; then \
			ready=1; break; \
		fi; \
		sleep 2; \
	done; \
	if [ "$$ready" != "1" ]; then \
		echo "CAVT did not become ready; inspect with: docker compose logs app"; \
		exit 1; \
	fi
	@printf '\nCAVT is ready: http://127.0.0.1:8000\nDemo password: configured by DEMO_PASSWORD in the root .env file\nUsers: cavt-staff, cavt-staff-two, cavt-reviewer, cavt-load-observer\n'

docker-up:
	docker compose up --build

docker-down:
	docker compose down
