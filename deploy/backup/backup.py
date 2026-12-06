"""pg_dump the SNC database and overwrite one Drive file with it.

Drive keeps the file's previous revisions (non-pinned revisions are purged after 30 days or 100
revisions), so a daily overwrite gives ~30 days of restorable dumps without retention code.
The service account only has Editor on that one file, which the owner created and shared; the
storage counts against the owner, since service accounts have no Drive quota of their own.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE (read-only role with pg_read_all_data),
GDRIVE_FILE_ID, GDRIVE_SA_JSON_B64 (service-account key, base64).
Restore: download a revision, then pg_restore --no-owner --no-privileges -d <db> <file>.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime

from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

DUMP = "/tmp/snc.dump"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files/{}?uploadType=multipart&fields=id,size,headRevisionId"


def main() -> int:
    file_id = os.environ["GDRIVE_FILE_ID"]
    info = json.loads(base64.b64decode(os.environ["GDRIVE_SA_JSON_B64"]))
    subprocess.run(["pg_dump", "-Fc", "-Z", "9", "--no-owner", "--no-privileges", "-f", DUMP], check=True)
    subprocess.run(["pg_restore", "-l", DUMP], check=True, stdout=subprocess.DEVNULL)  # readable archive
    data = open(DUMP, "rb").read()
    digest = hashlib.sha256(data).hexdigest()
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = {"description": f"snc pg_dump -Fc {stamp} sha256={digest}", "mimeType": "application/octet-stream"}
    boundary = "snc-backup-boundary"
    body = (
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
        f"--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/drive"]
    )
    resp = AuthorizedSession(creds).patch(
        UPLOAD.format(file_id),
        data=body,
        headers={"Content-Type": f"multipart/related; boundary={boundary}"},
        timeout=120,
    )
    if resp.status_code != 200:
        print(f"upload failed: {resp.status_code} {resp.text[:500]}", file=sys.stderr)
        return 1
    out = resp.json()
    print(f"backup ok {stamp} bytes={len(data)} sha256={digest} revision={out.get('headRevisionId')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
