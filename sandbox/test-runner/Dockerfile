FROM python:3.11-slim

# Non-root user for isolated patch verification
RUN useradd -m -u 10001 sandboxuser
WORKDIR /workspace

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt

USER sandboxuser
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

ENTRYPOINT ["pytest", "-q", "--tb=short"]
