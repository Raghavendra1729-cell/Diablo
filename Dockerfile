FROM node:20 AS frontend-builder
WORKDIR /app/chat-ui
COPY chat-ui/package*.json ./
RUN npm ci
COPY chat-ui/ .
RUN npm run build

FROM python:3.13-slim

RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir --upgrade pip setuptools

RUN useradd -m -u 1000 user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PORT=7860 \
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

ARG GIT_SHA=
ENV GIT_SHA=$GIT_SHA

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:7860/health', timeout=4)"

CMD ["gunicorn", "main:app", "-k", "uvicorn.workers.UvicornWorker", "--bind", "0.0.0.0:7860", "--workers", "1", "--timeout", "120", "--error-logfile", "-"]
