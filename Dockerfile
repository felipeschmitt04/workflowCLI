FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY scripts/ddl.sql ./scripts/ddl.sql

RUN pip install --no-cache-dir .

ENTRYPOINT ["workflowcli"]
