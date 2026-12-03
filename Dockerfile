# MAAPAK gauge task factory: the whole pipeline (generate, validate, evaluate, score) in one image.
# linux/amd64 is pinned so the same wheels render the same pixels everywhere (Apple silicon runs it emulated).
FROM --platform=linux/amd64 python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MPLBACKEND=Agg

# Tesseract is used by the legibility check (OCR of printed numbers at model size)
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# The OpenRouter key is passed at run time only: docker run -e OPENROUTER_API_KEY ...
# With no command, `start` prints the help, or serves the public app when a host sets PORT (Render, render.yaml).
ENTRYPOINT ["python", "-m", "factory"]
CMD ["start"]
