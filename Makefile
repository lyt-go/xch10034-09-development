.PHONY: install backend frontend test

install:
	cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
	cd frontend && npm ci

backend:
	cd backend && ./run.sh

frontend:
	cd frontend && npm run dev

test:
	cd backend && WORKBENCH_DB=/tmp/workbench_test.sqlite3 .venv/bin/python -m unittest discover -s tests
