FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/app/data

WORKDIR /app

# Сначала зависимости — слой кэшируется отдельно от кода
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Код сервиса
COPY . .

# Директория для файла SQLite; при запуске сюда монтируется именованный том:
#   docker run -d -p 8001:80 -v shorturl_data:/app/data shorturl-service
RUN mkdir -p /app/data
VOLUME /app/data

EXPOSE 80

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "80"]
