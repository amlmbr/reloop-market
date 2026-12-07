FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN pip install confluent-kafka==2.16.1 && useradd --system --uid 10001 gen
COPY generate.py .
USER gen
ENTRYPOINT ["python", "generate.py"]
CMD ["--bootstrap", "kafka:9092", "--scenario", "normal"]
