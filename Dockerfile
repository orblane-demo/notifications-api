# python:3.13-slim-trixie
FROM python@sha256:df4a11766eb1fc814c2c6ee97f40f2b1344721187b8ba625cd4339577823c1c3 AS build
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --require-hashes --no-deps --prefix=/opt/deps -r requirements.txt

# python:3.13-slim-trixie
FROM python@sha256:df4a11766eb1fc814c2c6ee97f40f2b1344721187b8ba625cd4339577823c1c3
ARG RELEASE=dev
WORKDIR /app
# The running image installs nothing, so it carries no installer.
RUN python -m pip uninstall --yes --root-user-action=ignore pip && rm -rf /usr/local/lib/python3.13/ensurepip
COPY --from=build /opt/deps /opt/deps
COPY src ./src
USER 65532:65532
ENV PYTHONPATH=/opt/deps/lib/python3.13/site-packages:/app/src
ENV PORT=8082
ENV METRICS_PORT=9082
ENV RELEASE=${RELEASE}
EXPOSE 8082
CMD ["python", "-m", "notifications_api.server"]
