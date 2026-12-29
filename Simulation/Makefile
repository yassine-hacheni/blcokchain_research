.PHONY: build test s1 s2 s3 analyze all s1-quick s2-quick s3-quick demo \
        run queue audit tamper profiles reputation sensitivity \
        test-local s1-local s2-local s3-local analyze-local queue-local audit-local \
        tamper-local profiles-local reputation-local sensitivity-local backend frontend \
        api api-local fabric-test fabric-deploy fabric-benchmark fabric-compare \
        clean-results help

JOBS ?= 4
PY ?= python3

help:
	@echo "Batch experiments (Docker): make test | s1 | s2 | s3 | analyze | all"
	@echo "Quick (Docker):            make s1-quick s2-quick s3-quick demo"
	@echo "Extra experiments:         make queue audit tamper profiles reputation sensitivity"
	@echo "Local (no Docker):         make test-local s1-local s2-local s3-local analyze-local"
	@echo "                           queue-local audit-local tamper-local profiles-local reputation-local sensitivity-local"
	@echo "Backend/UI:                make backend (uvicorn on :8000), frontend (npm dev on :5173)"

build:
	docker compose build

test:
	docker compose run --rm tests

s1:
	docker compose run --rm sim-batch

s2:
	docker compose run --rm sim-revocation

s3:
	docker compose run --rm -T sim-batch $(PY) -m src.run --config configs/s3_combined.yaml --jobs $(JOBS)

analyze:
	docker compose run --rm analysis

all: test s1 s2 s3 analyze

# Run any config inside the image: make run CONFIG=configs/s1_audit_strategies.yaml
run:
	docker compose run --rm -T sim-batch $(PY) -m src.run --config $(CONFIG) --jobs $(JOBS)

s1-quick:
	docker compose run --rm -T sim-batch $(PY) -m src.run --config configs/s1_batch_interval.yaml --quick --jobs $(JOBS)

s2-quick:
	docker compose run --rm -T sim-revocation $(PY) -m src.run --config configs/s2_revocation.yaml --quick --jobs $(JOBS)

s3-quick:
	docker compose run --rm -T sim-batch $(PY) -m src.run --config configs/s3_combined.yaml --quick --jobs $(JOBS)

demo: s1-quick s2-quick s3-quick analyze

queue:
	docker compose run --rm -T sim-batch $(PY) -m src.run --config configs/s1_queue_loads.yaml --jobs $(JOBS)

audit:
	docker compose run --rm -T sim-batch $(PY) -m src.run --config configs/s1_audit_strategies.yaml --jobs $(JOBS)

tamper:
	docker compose run --rm -T sim-batch $(PY) -m src.run --config configs/s1_tamper_scenarios.yaml --jobs $(JOBS)

profiles:
	docker compose run --rm -T sim-batch $(PY) -m src.run --config configs/s2_attack_profiles.yaml --jobs $(JOBS)

reputation:
	docker compose run --rm -T sim-batch $(PY) -m src.run --config configs/s2_reputation.yaml --jobs $(JOBS)

sensitivity:
	docker compose run --rm -T sim-batch $(PY) analysis/sensitivity.py --seeds 30 --jobs $(JOBS)

# --- local (host Python) equivalents ---
test-local:
	$(PY) -m pytest -q

s1-local:
	$(PY) -m src.run --config configs/s1_batch_interval.yaml --quick --jobs $(JOBS)

s2-local:
	$(PY) -m src.run --config configs/s2_revocation.yaml --quick --jobs $(JOBS)

s3-local:
	$(PY) -m src.run --config configs/s3_combined.yaml --quick --jobs $(JOBS)

queue-local:
	$(PY) -m src.run --config configs/s1_queue_loads.yaml --quick --jobs $(JOBS)

audit-local:
	$(PY) -m src.run --config configs/s1_audit_strategies.yaml --quick --jobs $(JOBS)

tamper-local:
	$(PY) -m src.run --config configs/s1_tamper_scenarios.yaml --quick --jobs $(JOBS)

profiles-local:
	$(PY) -m src.run --config configs/s2_attack_profiles.yaml --quick --jobs $(JOBS)

reputation-local:
	$(PY) -m src.run --config configs/s2_reputation.yaml --quick --jobs $(JOBS)

sensitivity-local:
	$(PY) analysis/sensitivity.py --seeds 5 --jobs $(JOBS)

analyze-local:
	$(PY) analysis/analyze.py

backend:
	$(PY) -m backend.app

api:
	docker compose up api

api-local: backend

frontend:
	cd frontend && npm run dev

# --- separate real Hyperledger Fabric prototype (needs Docker + fabric-samples) ---
fabric-test:
	cd fabric/chaincode/anchor && npm test

fabric-deploy:
	bash fabric/scripts/deploy.sh

fabric-benchmark:
	bash fabric/scripts/run_benchmark.sh --n 50 --concurrency 1

fabric-compare:
	$(PY) fabric/compare_with_sim.py

clean-results:
	find results -name "*.csv" -delete
	find results -name "*.png" -delete
