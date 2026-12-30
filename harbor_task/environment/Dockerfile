FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LC_ALL=C.UTF-8 \
    LANG=C.UTF-8

WORKDIR /app

# The task is stdlib-only: nothing is installed and no network is needed at build or run time.
COPY app/ /app/

# Sanity: the interpreter is present and the legacy pipeline runs (it produces wrong answers on purpose).
RUN python3 --version && python3 -m pipeline.cli run --input /app/data/dev --out /tmp/smoke_legacy && ls -la /tmp/smoke_legacy && rm -rf /tmp/smoke_legacy
