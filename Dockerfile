# python:3.13-slim-trixie
FROM python@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS build
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --require-hashes --no-deps --prefix=/opt/deps -r requirements.txt

# python:3.13-slim-trixie
FROM python@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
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
