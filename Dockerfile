# CircuitSight - reproducible pipeline image
# ngspice = Solver C (external cross-check), tesseract = OCR evidence check, make = task runner
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ngspice tesseract-ocr make \
 && rm -rf /var/lib/apt/lists/*

ENV MPLBACKEND=Agg \
    PYTHONIOENCODING=utf-8 \
    PYTHONHASHSEED=0 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# Default: offline demo (no API keys needed): regenerate tasks, validate, rebuild report from cache
CMD ["make", "demo"]
