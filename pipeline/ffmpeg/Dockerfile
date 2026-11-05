# Bước EXTRACT_AUDIO: ffmpeg + boto3, chạy trên Fargate ARM64.
FROM public.ecr.aws/docker/library/debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg python3 python3-boto3 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --uid 10001 --no-create-home ffmpeg
WORKDIR /app
COPY extract.py .
USER ffmpeg

ENTRYPOINT ["python3", "/app/extract.py"]
