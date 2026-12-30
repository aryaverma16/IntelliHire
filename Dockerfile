FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OMP_NUM_THREADS=2 \
    OPENBLAS_NUM_THREADS=1 \
    TOKENIZERS_PARALLELISM=false \
    HF_HOME=/home/intellihire/.cache/huggingface \
    PORT=10000

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates ffmpeg libgomp1 libpq5 tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && ffmpeg -version >/dev/null && ffprobe -version >/dev/null \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin intellihire \
    && install -d -o intellihire -g intellihire -m 0700 /app/uploads

# Resolve only torch from the CPU index. Install the rest from PyPI in one
# transaction with that wheel, so the resolver cannot substitute CUDA torch.
COPY backend/requirements.txt backend/requirements.txt
RUN python -m pip download --no-cache-dir --only-binary=:all: --no-deps \
        --index-url https://download.pytorch.org/whl/cpu \
        --dest /tmp/torch 'torch==2.16.0+cpu' \
    && python -m pip install --no-cache-dir --only-binary=:all: \
        /tmp/torch/*.whl -r backend/requirements.txt \
    && rm -rf /tmp/torch \
    && python -m pip check

COPY backend/app/ backend/app/
USER intellihire
EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/healthz', timeout=3).close()"
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port \"${PORT:-10000}\" --workers 1"]
