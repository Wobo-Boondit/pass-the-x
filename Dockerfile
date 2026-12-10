FROM python:3.12-slim
RUN pip install --no-cache-dir pillow==12.3.0 numpy==2.5.2 && useradd -r -u 10001 app
WORKDIR /app
COPY render.py server.py ./
COPY assets ./assets
COPY public ./public
USER app
EXPOSE 8793
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8793/healthz',timeout=4)"
CMD ["python", "-u", "server.py"]
