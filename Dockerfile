FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends curl poppler-utils tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng openjdk-17-jre-headless unzip && rm -rf /var/lib/apt/lists/*
# official KoSIT validator and its XRechnung configuration, unmodified, both Apache-2.0
RUN set -e; mkdir -p /opt/kosit/conf; cd /opt/kosit; G=https://github.com/itplr-kosit; \
 curl -fsSL -o validator.jar $G/validator/releases/download/v1.6.3/validator-1.6.3-standalone.jar; \
 curl -fsSL -o conf.zip $G/validator-configuration-xrechnung/releases/download/v2026-08-31/xrechnung-3.0.2-validator-configuration-2026-08-31.zip; \
 printf '%s  %s\n' 799e64befca97d4080e03608c80b85dd5a5ecc5f4ae4f35d1116ec2855b9a7c9 validator.jar 2530cd107c414511c5d0462ec10f886910395abfca820db82e83d70bf01221a8 conf.zip | sha256sum -c -; \
 unzip -q conf.zip -d conf; rm conf.zip
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --no-create-home app
COPY app ./app
USER 10001
ARG SOURCE_COMMIT=""
ENV SOURCE_COMMIT=$SOURCE_COMMIT
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-server-header","--workers","1","--timeout-keep-alive","30"]
