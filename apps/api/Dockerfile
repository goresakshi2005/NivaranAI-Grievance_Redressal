FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# Mirror the repo layout so data/ resolves to /nivaran/data (see docs/DECISIONS.md #2)
WORKDIR /nivaran/apps/api
COPY pyproject.toml ./
# Offline-capable install: if apps/api/wheels/ holds Linux wheels (scripts/download_wheels.sh),
# install from them without touching the network; otherwise fall back to PyPI. (docs/DECISIONS.md #10)
COPY wheels ./wheels
RUN if ls wheels/*.whl >/dev/null 2>&1; then pip install --no-index wheels/*.whl ; else pip install . ; fi \
    && rm -rf wheels
COPY app ./app
COPY tests ./tests
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
