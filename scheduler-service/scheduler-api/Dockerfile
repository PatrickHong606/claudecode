FROM scheduler-base:latest

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY ../shared /app/shared
COPY . /app/scheduler_api

ENV PYTHONPATH=/app
EXPOSE 8000

CMD ["uvicorn", "scheduler_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
