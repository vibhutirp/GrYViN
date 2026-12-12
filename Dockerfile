# Public, read-only rival tracker for Azure Container Apps.
# It polls only public match endpoints; no team token is baked in or needed.
FROM python:3.12-slim
WORKDIR /app
COPY tracker/ ./tracker/
ENV PYTHONUNBUFFERED=1
RUN mkdir -p /data
EXPOSE 8080
CMD ["python3", "-u", "tracker/watch.py", "--serve", "8080", "--host", "0.0.0.0", \
     "--db", "/data/tracker.db", "--html", "/data/status.html"]
