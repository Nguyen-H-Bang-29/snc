# Daily pg_dump -> Google Drive (SPEC v0.11 §7 backups; NEXT_ITERATION D5).
FROM postgres:16-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-google-auth python3-requests ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY backup.py /usr/local/bin/snc-backup
USER postgres
CMD ["python3", "/usr/local/bin/snc-backup"]
