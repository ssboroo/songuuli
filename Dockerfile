FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home monitor && mkdir /data && chown monitor /data
COPY server.py operations.py scheduler.py services.py index.html ./
ENV SONGUULI_DB=/data/workspaces.sqlite3 PYTHONDONTWRITEBYTECODE=1
USER monitor
VOLUME ["/data"]
EXPOSE 8000
CMD ["uvicorn","server:app","--host","0.0.0.0","--port","8000"]
