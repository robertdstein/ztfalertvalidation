FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg \
    ZTF_DATA_DIR=/data

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY ztfalertvalidation ./ztfalertvalidation

RUN pip install --no-cache-dir .

RUN useradd --create-home validation && mkdir /data && chown validation /data
USER validation

EXPOSE 8000

ENTRYPOINT ["ztfalertvalidation-serve"]
