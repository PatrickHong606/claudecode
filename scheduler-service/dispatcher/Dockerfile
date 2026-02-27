FROM scheduler-base:latest

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY ../shared /app/shared
COPY . /app/dispatcher

ENV PYTHONPATH=/app
EXPOSE 8001

CMD ["uvicorn", "dispatcher.main:app", "--host", "0.0.0.0", "--port", "8001"]
