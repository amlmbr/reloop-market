FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt && useradd --system --uid 10001 relay
COPY relay.py .
USER relay
EXPOSE 9108
CMD ["python", "relay.py"]
