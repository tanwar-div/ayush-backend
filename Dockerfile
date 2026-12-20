FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /service
COPY requirements.txt .
# /service is owned by the app user so the local SQLite fallback also works with plain `docker run`
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --system --home-dir /service kharchiq \
    && chown kharchiq /service
COPY --chown=kharchiq app app
USER kharchiq
EXPOSE 8000
# Render and most hosts pass the port to use in $PORT; fall back to 8000 for local Docker.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
