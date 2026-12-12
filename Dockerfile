FROM python:3.11-slim
WORKDIR /app
COPY src /app/src
COPY tests /app/tests
ENV PYTHONPATH=/app/src
CMD ["python3", "-m", "gradrelay", "--db", "/data/relay.db", "serve", "--port", "24241"]
