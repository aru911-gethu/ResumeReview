# Internal-only PDF renderer. Pinned Playwright release with its bundled Chromium.
# Pin the image digest as well once it has been pulled and reviewed (see DEPLOY-WORKSPACE.md).
FROM mcr.microsoft.com/playwright/python:v1.49.1-noble

USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip install --no-cache-dir --break-system-packages "playwright==1.49.1" \
 && test -f /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf \
 && test -f /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf \
 && id pwuser \
 && python -c "import sys, importlib.metadata as m; sys.exit(0 if m.version('playwright') == '1.49.1' else 1)"

WORKDIR /srv/renderer
COPY template.py server.py ./
USER pwuser
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=4).status==200 else 1)"

CMD ["python", "server.py"]
