# Chatterbox TTS microservice (FastAPI)
# CPU-first image: instala PyTorch CPU wheels.

FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    ffmpeg \
  && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

# Install PyTorch CPU wheels first (then the rest).
RUN pip install --no-cache-dir --upgrade pip \
  && pip install --no-cache-dir torch torchaudio --index-url https://download.pytorch.org/whl/cpu

RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8001

ENV CHATTERBOX_REFERENCE_DIR=audio_prompts
ENV CHATTERBOX_DEVICE=cpu

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]

