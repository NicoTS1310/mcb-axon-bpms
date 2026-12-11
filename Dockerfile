FROM node:20-slim AS frontend
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY index.html vite.config.ts tsconfig*.json ./
COPY src ./src
RUN npm run build

FROM python:3.14-slim AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app/backend DOCUMENT_STORAGE_PATH=/data/documents
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY --from=frontend /app/dist ./dist

EXPOSE 8000
CMD ["sh", "-c", "python -m app.seed_admin && python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
