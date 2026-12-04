FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements*.txt ./
RUN pip install -r requirements-model.txt
COPY clawback ./clawback
COPY samples ./samples
RUN useradd --create-home app && chown -R app /app
USER app
ENV CLAWBACK_HOST=0.0.0.0
EXPOSE 8000
CMD ["python", "-m", "clawback.web.app"]
