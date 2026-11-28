FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY static ./static
COPY assets ./assets
COPY fixtures ./fixtures

RUN pip install --no-cache-dir -U pip && pip install --no-cache-dir .

ENV VIBE26_BUNDLE=/app/fixtures/lab_bundle.json
EXPOSE 8026

CMD ["vibe26", "serve", "--host", "0.0.0.0", "--port", "8026", "--bundle", "/app/fixtures/lab_bundle.json"]