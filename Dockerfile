FROM python:3.12-slim

# RapidOCR (PP-OCRv5 latino) é o motor principal; o Tesseract com
# português/inglês/espanhol fica como reserva.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-por tesseract-ocr-eng tesseract-ocr-spa \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY static ./static
# Pré-baixa os modelos do RapidOCR para a imagem não depender de rede
# na primeira conversão.
RUN python -c "from app.ocr import RapidEngine; RapidEngine()._load()"

ENV FOLHEIA_DATA=/app/data
VOLUME ["/app/data"]
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
