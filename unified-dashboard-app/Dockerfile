# ── Stage 1: Build dependencies ──
FROM python:3.11-slim AS builder

WORKDIR /build

COPY requirements.txt .

RUN apt-get update && apt-get install -y --no-install-recommends gcc \
    && pip install --no-cache-dir --prefix=/install -r requirements.txt \
    && rm -rf /var/lib/apt/lists/*

# ── Stage 2: Final minimal image ──
FROM python:3.11-slim

WORKDIR /app

# bsdtar: opens the .rar / .zip reports uploaded on the Huawei dashboard
RUN apt-get update && apt-get install -y --no-install-recommends libarchive-tools \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /install /usr/local

COPY .env .
COPY app/ ./app/

EXPOSE 5051

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "5051"]
