# Build context is the repository root (see docker-compose.yml) so the versioned
# prompts/ folder can be baked into the image.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TIKTOKEN_CACHE_DIR=/app/.tiktoken_cache \
    PROMPTS_DIR=/app/prompts

WORKDIR /app
COPY services/ai-assistant-service/requirements.txt .
RUN pip install -r requirements.txt
# Pre-download the tokenizer so the container needs no internet access for tokenisation
RUN python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"

COPY services/ai-assistant-service/ .
COPY prompts/ /app/prompts/
# Experiment framework (E0-E5): run with `docker compose exec ai-assistant-service python experiments/run_experiments.py`
COPY eval/questions.json eval/expected_answers.json /app/eval/
COPY scripts/run_experiments.py /app/experiments/run_experiments.py
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=4).status==200 else 1)"

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
