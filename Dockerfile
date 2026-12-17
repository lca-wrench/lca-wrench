# LCA Wrench as a multi-user server: gateway with accounts in front of one worker process per user and team project.
# See SERVER.md. The desktop app (start.sh, Mac/Windows packages) does not use this file.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# tini as PID 1 reaps the processes a stopped worker leaves behind (Monte Carlo pools)
RUN apt-get update && apt-get install -y --no-install-recommends tini && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-lock.txt requirements-server.txt ./
# two steps: the lock carries hashes (pip then wants them for every package of the same call)
RUN pip install --require-hashes -r requirements-lock.txt
RUN pip install -r requirements-server.txt
COPY lca_wrench ./lca_wrench
COPY setup_daten.py ./

RUN useradd --system --uid 1000 --user-group --home-dir /data --no-create-home lcaw \
    && mkdir -p /data /templates && chown lcaw:lcaw /data /templates
USER lcaw

ENV LCA_WRENCH_DATA=/data LCA_WRENCH_TEMPLATES=/templates LCA_WRENCH_RUN_DIR=/tmp/lcaw-run \
    PYTHONWARNINGS="ignore::UserWarning,ignore::DeprecationWarning"
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/gw/health')"
ENTRYPOINT ["tini", "--"]
CMD ["python", "-m", "lca_wrench.server", "serve", "--host", "0.0.0.0", "--port", "8080"]
