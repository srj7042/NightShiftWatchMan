FROM python:3.11-slim

RUN useradd -m -u 10001 nightshift
WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./
COPY sandbox/vulnerable-app/ /sandbox/vulnerable-app/
COPY scenarios/ /scenarios/

USER nightshift
EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
