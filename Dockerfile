FROM python:3.14-slim-bookworm@sha256:e60ad028afdcdd14772a3d46decf0eaf616720f9102aeb4397a2045ff6718c3d
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/var/lib/huawei-pulse
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --disable-pip-version-check --no-cache-dir --require-hashes -r requirements.txt \
 && groupadd --gid 10001 pulse && useradd --system --uid 10001 --gid pulse --no-create-home pulse \
 && install -d -o pulse -g pulse -m 0700 /var/lib/huawei-pulse
COPY pulse ./pulse
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3).close()"]
CMD ["python","-m","uvicorn","pulse.web:app","--host","0.0.0.0","--port","8080","--workers","1","--no-access-log","--no-proxy-headers"]

