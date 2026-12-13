FROM caddy:2.10.2-alpine AS proxy
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    IMMORADAR_DATABASE_PATH=/app/var/immoradar.db
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --uid 10001 --create-home app \
    && mkdir -p /app/var && chown app:app /app/var
RUN apt-get update \
    && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
COPY --from=proxy /usr/bin/caddy /usr/bin/caddy
# Render does not grant NET_BIND_SERVICE. Our proxy uses unprivileged PORT,
# so strip the upstream file capability before executing it as the app user.
RUN python -c "import os; p='/usr/bin/caddy'; a='security.capability'; os.removexattr(p, a) if a in os.listxattr(p) else None"
COPY --chown=app:app . .
# Search and sharing metadata must be present before JavaScript starts.
RUN python -m services.public_seo
# Exercise the exact reader with multi-page fictional PDFs and a real JPEG.
# No API calls, user documents, credentials or database access in this check.
RUN python -m scripts.verify_document_examples
# The launcher owns the mounted directory, then drops root before migrations
# or any server starts. No database is initialized in the build image.
EXPOSE 10000
CMD ["python", "-m", "scripts.render_server"]
