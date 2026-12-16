FROM python:3.12-alpine

# Same UID as YAMS's default PUID, so the read-only config folders are readable.
RUN adduser -D -H -u 1000 yams \
 && mkdir -p /data/state /data/backups \
 && chown -R yams:yams /data

COPY dashboard/ /app/dashboard/
COPY setup/ /app/setup/

ENV PYTHONUNBUFFERED=1 \
    PROFILE_PATH=/config/profile.json \
    DATA_DIR=/data \
    STATE_DIR=/data/state \
    BACKUP_DIR=/data/backups \
    PORT=8000

USER yams
WORKDIR /app/dashboard
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD wget -qO /dev/null http://127.0.0.1:8000/ || exit 1
CMD ["python3", "server.py"]
