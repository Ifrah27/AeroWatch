FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY aerowatch/ aerowatch/
COPY data/*.json data/*.db data/
COPY data/frames/ data/frames/
COPY --from=ui /ui/dist frontend/dist
EXPOSE 8000
CMD ["sh", "-c", "uvicorn aerowatch.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
