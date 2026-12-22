# Orla, the simulated bank (ADR-0052). Its own image: it talks to the orchestrator over HTTP.
# Official Docker image via its AWS public mirror: no Docker Hub sign-in, so no shared-IP blocks.
FROM public.ecr.aws/docker/library/python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

RUN useradd --create-home appuser
USER appuser

EXPOSE 8100
HEALTHCHECK --interval=15s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8100/health')"
CMD ["uvicorn", "--factory", "bank_sim.main:create_app", "--host", "0.0.0.0", "--port", "8100"]
