DATA ?= labels/dev

.PHONY: eval
ifeq ($(OS),Windows_NT)
PYTHON ?= py -3.11
eval:
	set "DATA=$(DATA)" && $(PYTHON) evals/run_eval.py
else
PYTHON ?= python3
eval:
	DATA="$(DATA)" $(PYTHON) evals/run_eval.py
endif
