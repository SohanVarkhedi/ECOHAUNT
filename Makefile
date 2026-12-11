# Shared entry points. Frozen after hour 1; Siddharth (integration lead) owns this file.
PY ?= .venv/bin/python
PORT ?= 8000

.PHONY: setup wheels data train eval mc rl all-models run test check demo clean

setup:            ## create venv and install (needs internet once, or a ./wheels cache)
	python3 -m venv .venv
	@if [ -d wheels ]; then .venv/bin/pip install --no-index --find-links wheels -r requirements.txt; \
	else .venv/bin/pip install -r requirements.txt; fi

wheels:           ## download every dependency into ./wheels for offline installs
	python3 -m pip download -r requirements.txt -d wheels

data:             ## Sohan: build data_engine/out/greencampus.db (history + ground truth)
	$(PY) -m data_engine.build

train:            ## Sohan: fit baseline, robust z, Isolation Forest, CUSUM -> out/models/ + model_card.json
	$(PY) -m data_engine.models.train

eval:             ## Sohan: scorecard.json + anomalies table (uses ground truth for scoring only)
	$(PY) -m data_engine.analytics.evaluate

mc:               ## Sohan: montecarlo.json (1,000 semesters)
	$(PY) -m data_engine.analytics.montecarlo

rl:               ## Sohan: Q-learning on Siddharth's World -> rl.json + ghost_*.json (~3 min)
	$(PY) -m data_engine.analytics.rl_agent

all-models: data train eval mc rl

run:              ## serve API + frontend on http://0.0.0.0:$(PORT)
	$(PY) -m uvicorn backend.app.main:app --host 0.0.0.0 --port $(PORT)

test:
	$(PY) -m pytest -q

check:            ## fixtures and outputs match contracts
	$(PY) scripts/check_contracts.py

demo: data train run    ## fresh data and models, then serve

clean:
	rm -rf data_engine/out/*.db data_engine/out/*.json data_engine/out/models
