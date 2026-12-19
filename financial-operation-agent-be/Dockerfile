FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN pip install -r requirements.txt \
    && useradd --create-home --uid 10001 appuser

COPY alembic.ini .
COPY app ./app
USER appuser

# Forwarded client IPs (X-Forwarded-For) are trusted only from these proxy addresses.
# Set it to your reverse proxy's IP; never "*" while the API port is reachable directly,
# or clients could fake their IP and dodge the sign-in limit.
ENV FORWARDED_ALLOW_IPS=127.0.0.1

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"

# Migrate first, then serve. Use one worker: the sign-in limiter keeps its counters in memory.
CMD ["sh", "-c", "python -m app.migrate && exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers"]
