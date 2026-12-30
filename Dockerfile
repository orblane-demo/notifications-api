# python:3.13-slim-bookworm
FROM python@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72 AS build
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --require-hashes --no-deps --prefix=/opt/deps -r requirements.txt

# python:3.13-slim-bookworm
FROM python@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72
WORKDIR /app
COPY --from=build /opt/deps /opt/deps
COPY src ./src
USER 65532:65532
ENV PYTHONPATH=/opt/deps/lib/python3.13/site-packages:/app/src
ENV PORT=8082
EXPOSE 8082
CMD ["python", "-m", "notifications_api.server"]
