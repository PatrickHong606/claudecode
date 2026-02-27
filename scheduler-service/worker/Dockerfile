FROM scheduler-base:latest

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY ../shared /app/shared
COPY . /app/worker

# config.yaml is mounted per-machine via volume
ENV PYTHONPATH=/app
ENV WORKER_CONFIG=/app/worker/config.yaml
EXPOSE 8002

CMD ["uvicorn", "worker.main:app", "--host", "0.0.0.0", "--port", "8002"]
