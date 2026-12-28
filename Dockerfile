FROM node:24-bookworm-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8 AS frontend-builder
WORKDIR /app/chat-ui
COPY chat-ui/package*.json ./
RUN npm ci
COPY chat-ui/ .
RUN npm run build

FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir --upgrade pip setuptools

RUN useradd -m -u 1000 user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PORT=8200 \
    PYTHONPATH=/home/user/app/backend \
    FASTEMBED_CACHE_PATH=/home/user/app/models

RUN mkdir -p /home/user/app/backend && chown -R user:user /home/user/app
WORKDIR /home/user/app/backend
USER user

COPY --chown=user:user backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=user:user backend/scripts/pre_download.py /home/user/app/pre_download.py
RUN python /home/user/app/pre_download.py

COPY --chown=user:user backend/ ./
# Diablo indexes these two about itself (eval/corpus.yaml).
COPY --chown=user:user README.md /home/user/app/README.md
COPY --chown=user:user docs/ARCHITECTURE.md /home/user/app/docs/ARCHITECTURE.md
COPY --chown=user:user --from=frontend-builder /app/chat-ui/dist /home/user/app/chat-ui/dist

ARG GIT_SHA=dev
ENV GIT_SHA=$GIT_SHA

EXPOSE 8200

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8200/health', timeout=4)"

CMD ["gunicorn", "main:app", "-k", "uvicorn.workers.UvicornWorker", "--bind", "0.0.0.0:8200", "--workers", "1", "--timeout", "120", "--error-logfile", "-"]
