# Lexora - single image: builds the React app, serves it and the API from FastAPI (same origin).
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
# package-lock.json pins every version, so every build is the same: commit it (run npm install once in frontend/).
# Without it the build still works but takes the newest versions allowed by package.json, with a warning.
RUN if [ -f package-lock.json ]; then npm ci; else echo "WARNING: frontend/package-lock.json missing - versions are not pinned" && npm install; fi
COPY frontend/ ./
RUN npm run build

# numpy 2.5 needs Python 3.12 or newer (Docker allows no comment on the FROM line itself)
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 lexora
WORKDIR /srv/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && python -m spacy download en_core_web_sm
COPY backend/ .
# for "Retrain" (Settings -> Model): the 2,000 base documents and the gate's cached hand-made texts.
# Retrained versions are written to $DATA_DIR/models on the persistent disk, never into the image.
COPY dataset/processed/training_data.csv dataset/processed/gate_texts.json /srv/dataset/processed/
COPY --from=web /web/dist /srv/frontend/dist
ENV DATA_DIR=/var/data PYTHONUNBUFFERED=1 ENVIRONMENT=production LOG_FORMAT=json \
    STEP_DELAY=0 TRUST_PROXY_HEADERS=true
RUN mkdir -p /var/data && chown -R lexora /var/data && chmod -R a-w /srv/backend/app/ml
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health').status==200 else 1)"
# A disk mounted at /var/data (Render, docker -v) replaces the folder above with one owned by root, so the
# container starts as root only to hand that folder (and anything already in it) to the lexora user, then switches to lexora (setpriv,
# part of util-linux) before the app starts: the application itself never runs as root.
CMD ["sh", "-c", "chown -R lexora:lexora /var/data; exec setpriv --reuid=lexora --regid=lexora --init-groups uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
