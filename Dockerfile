FROM node:26-bookworm-slim@sha256:4a5807762790d6e489c993634938788d597859e636be4c5219f4f3690119ba2f AS frontend-builder
WORKDIR /app/chat-ui
COPY chat-ui/package*.json ./
RUN npm ci
COPY chat-ui/ .
RUN npm run build

FROM python:3.15-slim@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d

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
COPY --chown=user:user --from=frontend-builder /app/chat-ui/dist /home/user/app/chat-ui/dist

ARG GIT_SHA=dev
ENV GIT_SHA=$GIT_SHA

EXPOSE 8200

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8200/health', timeout=4)"

CMD ["gunicorn", "main:app", "-k", "uvicorn.workers.UvicornWorker", "--bind", "0.0.0.0:8200", "--workers", "1", "--timeout", "120", "--error-logfile", "-"]
