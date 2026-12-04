.PHONY: install run test check doctor
install:
	python -m pip install -r requirements-dev.txt
run:
	python -m clawback.web.app
test:
	python -m pytest -q
check:
	python -m ruff check clawback scripts tests
	python -m ruff format --check clawback scripts tests
doctor:
	python scripts/doctor.py
