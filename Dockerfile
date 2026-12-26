# Single-container web deploy: build the SPA, then have FastAPI serve it
# same-origin alongside /api and /ws. Used by Render/Railway/Fly/HF Spaces,
# which auto-build this Dockerfile on every push to the connected repo.

# ---- Stage 1: build the frontend ----
FROM node:20-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm install
COPY frontend/ ./
# Same-origin: the backend that serves this SPA is the API, so base is relative.
ENV VITE_API_BASE=""
RUN npm run build

# ---- Stage 2: backend + bundled SPA ----
FROM python:3.11-slim AS backend
WORKDIR /app
# build-essential only if a dep needs compiling; most are wheels. Kept minimal.
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
# Drop the built SPA where main.py looks for it (backend/static → served at "/").
COPY --from=frontend /app/frontend/dist ./static
# Hosts inject $PORT; default 8000. (HF Spaces: set app_port: 8000 in README.)
ENV PORT=8000
EXPOSE 8000
CMD ["python", "main.py"]
