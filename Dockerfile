FROM python:3.12-slim
WORKDIR /srv
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY run.py ./
COPY backend/ backend/

RUN useradd --create-home svc && mkdir /data && chown -R svc /data /srv
USER svc
ENV DATABASE_URL=sqlite:////data/hms.db EXPORT_FOLDER=/data/exports
EXPOSE 5000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:5000/health')"
CMD ["gunicorn", "--preload", "--workers", "2", "--bind", "0.0.0.0:5000", "run:app"]
