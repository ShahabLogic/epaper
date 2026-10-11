# syntax=docker/dockerfile:1
# PaperDesk API — production image.
# Stage 1 installs Python packages into a virtualenv. Stage 2 is the runtime: it carries the
# WeasyPrint/Pango libraries, the bundled Urdu fonts and the application, runs as a non-root
# user, and contains no test or development files.

FROM python:3.12-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY requirements.txt /tmp/requirements.txt
RUN /opt/venv/bin/pip install --no-compile -r /tmp/requirements.txt

FROM python:3.12-slim AS runtime
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 \
      libfontconfig1 libffi8 shared-mime-info fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
RUN groupadd --system --gid 10001 paperdesk \
 && useradd --system --uid 10001 --gid paperdesk --home-dir /app --shell /usr/sbin/nologin paperdesk

COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY seed_data ./seed_data
COPY scripts/create_user_entry.sh /usr/local/bin/create-user
COPY scripts/export_bank.py scripts/restore_bank.py scripts/bank_counts.py ./scripts/

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APP_ENV=production
USER paperdesk
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--workers", "2"]
