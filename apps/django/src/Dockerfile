FROM python:3.13-slim AS driver-builder
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential default-libmysqlclient-dev pkg-config \
    && pip wheel --no-deps --wheel-dir /wheels 'mysqlclient>=2.2.1,<3' \
    && rm -rf /var/lib/apt/lists/*

FROM python:3.13-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends libmariadb3 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=driver-builder /wheels/ /opt/websoft9/wheels/