"""Amazon S3 helpers. One private bucket; the first path segment is the "area":
raw/ (unmodified dataset), processed/ (clean tables, embeddings, models), results/<run>/ and deploy/.

boto3 takes its credentials from the default chain, which on EC2 resolves to the instance
profile (IAM role) and on ECS Fargate to the task role. Nothing here reads an access key."""
import json
from functools import lru_cache
from pathlib import Path

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.exceptions import ClientError

from . import config

_TC = TransferConfig(multipart_threshold=64 * 2**20, max_concurrency=8)


@lru_cache(maxsize=1)
def client():
    if not config.S3_BUCKET:
        raise RuntimeError("S3_BUCKET is not set (see /etc/semcache.env)")
    return boto3.client("s3", region_name=config.AWS_REGION)


def key(area: str, name: str) -> str:
    return f"{area}/{name}"


def uri(area: str, name: str) -> str:
    return f"s3://{config.S3_BUCKET}/{key(area, name)}"


def upload(area: str, local_path, name: str | None = None, overwrite: bool = True) -> str:
    local_path = Path(local_path)
    name = name or local_path.name
    client().upload_file(str(local_path), config.S3_BUCKET, key(area, name), Config=_TC)
    print(f"[s3] uploaded {local_path.name} -> {uri(area, name)} "
          f"({local_path.stat().st_size / 1e6:.1f} MB)", flush=True)
    return key(area, name)


def upload_dir(area: str, local_dir, prefix: str = "") -> int:
    local_dir = Path(local_dir)
    n = 0
    for p in sorted(local_dir.rglob("*")):
        if p.is_file():
            upload(area, p, prefix + p.relative_to(local_dir).as_posix())
            n += 1
    return n


def download(area: str, name: str, local_path) -> Path:
    local_path = Path(local_path)
    local_path.parent.mkdir(parents=True, exist_ok=True)
    client().download_file(config.S3_BUCKET, key(area, name), str(local_path), Config=_TC)
    print(f"[s3] downloaded {uri(area, name)} ({local_path.stat().st_size / 1e6:.1f} MB)", flush=True)
    return local_path


def exists(area: str, name: str) -> bool:
    try:
        client().head_object(Bucket=config.S3_BUCKET, Key=key(area, name))
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
            return False
        raise


def list_objects(area: str, prefix: str = "") -> list[str]:
    """Object names under area/prefix, relative to the area."""
    out = []
    pag = client().get_paginator("list_objects_v2")
    for page in pag.paginate(Bucket=config.S3_BUCKET, Prefix=key(area, prefix)):
        out += [o["Key"][len(area) + 1:] for o in page.get("Contents", [])]
    return out


list_blobs = list_objects  # name used by older jobs


def list_dirs(area: str, prefix: str = "") -> list[str]:
    """Immediate "sub-folders" under area/prefix."""
    pag = client().get_paginator("list_objects_v2")
    out = []
    for page in pag.paginate(Bucket=config.S3_BUCKET, Prefix=key(area, prefix), Delimiter="/"):
        out += [p["Prefix"][len(key(area, prefix)):].rstrip("/") for p in page.get("CommonPrefixes", [])]
    return out


def get_bytes(area: str, name: str) -> bytes:
    return client().get_object(Bucket=config.S3_BUCKET, Key=key(area, name))["Body"].read()


def head(area: str, name: str) -> dict | None:
    try:
        return client().head_object(Bucket=config.S3_BUCKET, Key=key(area, name))
    except ClientError:
        return None


def put_json(area: str, name: str, obj) -> str:
    client().put_object(Bucket=config.S3_BUCKET, Key=key(area, name),
                        Body=json.dumps(obj, indent=2).encode(), ContentType="application/json")
    print(f"[s3] wrote {uri(area, name)}", flush=True)
    return key(area, name)


def get_json(area: str, name: str):
    return json.loads(get_bytes(area, name))
