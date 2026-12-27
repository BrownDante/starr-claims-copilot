FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY api ./api
COPY extraction ./extraction
COPY evals ./evals
COPY rules ./rules
COPY worker ./worker

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
