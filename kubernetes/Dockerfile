# Optional: self-contained client image (instead of python:3.11-slim +
# ConfigMap-injected script). Build from the repository root:
#   docker build -f kubernetes/Dockerfile -t <user>/dash-client:v1 .
FROM python:3.11-slim
WORKDIR /app
COPY requirements-client.txt .
RUN pip install --no-cache-dir -r requirements-client.txt
COPY client/dash_client.py .
ENTRYPOINT ["python3", "dash_client.py"]
CMD ["bba", "/tmp/bba.csv", "--print-csv"]
