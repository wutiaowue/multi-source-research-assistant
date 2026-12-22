set windows-shell := ["powershell.exe", "-NoProfile", "-Command"]

default:
    just --list

dev-backend:
    uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000

web:
    pnpm --dir frontend dev

test:
    uv run --locked python -m unittest discover -s tests -v

e2e:
    uv run --locked python -m tests.e2e
