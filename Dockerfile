FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1
COPY requirements.txt requirements-optional.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-optional.txt
COPY . .
EXPOSE 8000
# If indexing fails (for example a wrong key) the server still starts and shows the reason.
CMD ["sh", "-c", "python -m app.cli ingest; exec python -m app.cli serve --host 0.0.0.0 --port ${PORT:-10000}"]
