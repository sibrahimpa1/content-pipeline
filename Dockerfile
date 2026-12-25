FROM python:3.12-slim
WORKDIR /app
COPY requirements-service.txt .
RUN pip install --no-cache-dir -r requirements-service.txt "anthropic>=2.25,<3"
COPY cadence ./cadence
RUN useradd --system --uid 10001 cadence && mkdir -p /app/var && chown cadence /app/var
USER cadence
ENV CADENCE_SERVICE=1 CADENCE_DB=/app/var/service.db PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=2)"]
CMD ["uvicorn", "cadence.api:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "20"]
