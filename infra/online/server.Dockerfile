FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml README.md /app/
COPY src /app/src

RUN pip install --no-cache-dir -e .

EXPOSE 8080

CMD ["sh", "-c", "fingerprint-edge online-qc && python -m http.server 8080 --directory /app"]
