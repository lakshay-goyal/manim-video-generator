"""Where the files are kept: Cloudflare R2, or a Docker container when R2 is not set up.

The container (docker-compose.yml) speaks the same S3 API as R2, so both use the same code.

Keys:  videos/<video id>/final.mp4, captions.vtt, thumbnail.jpg, plan.json, log.txt, scenes/01.py
"""

from __future__ import annotations

import os
import re
import tempfile
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import quote

import boto3
from boto3.exceptions import S3UploadFailedError
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from tutor.config import ROOT
from tutor.llm import AgentError

from . import containers

LINK_SECONDS = 6 * 3600  # long, because a player asks for more of the file whenever it seeks
R2_KEYS = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")


class Store(ABC):
    """Files by key. Methods block and may be called from any thread."""

    kind: Literal["r2", "docker", "folder"]

    @abstractmethod
    def put(self, key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    def put_file(self, key: str, path: Path, content_type: str) -> None: ...

    @abstractmethod
    def get(self, key: str) -> bytes | None:
        """The content, or None if there is no such key."""

    @abstractmethod
    def list(self, prefix: str) -> list[str]:
        """Every key that starts with the prefix, sorted."""

    @abstractmethod
    def delete_prefix(self, prefix: str) -> None:
        """Delete every key that starts with the prefix."""

    @abstractmethod
    def url(self, key: str, download_name: str | None = None) -> str | None:
        """A temporary public link, or None if the store has none (then use `path`)."""

    @abstractmethod
    def path(self, key: str) -> Path | None:
        """The file on this machine, or None if it is missing or stored elsewhere."""

    @abstractmethod
    def check(self) -> None:
        """Raise AgentError with a message for the user if the store cannot be used."""


def _disposition(name: str) -> str:
    """An attachment header that is safe for any title, with the full name for modern browsers."""
    name = re.sub(r'[\x00-\x1f\x7f"\\/:*?<>|]+', " ", name)
    name = re.sub(r"\s+", " ", name).strip(" .") or "video.mp4"
    plain = " ".join(name.encode("ascii", "ignore").decode().split()) or "video.mp4"
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"


class R2Store(Store):
    kind = "r2"

    def __init__(
        self, account: str, key_id: str, secret: str, bucket: str, endpoint: str | None = None
    ):
        self._bucket = bucket
        self._s3 = boto3.client(
            "s3",
            endpoint_url=endpoint or f"https://{account}.r2.cloudflarestorage.com",
            aws_access_key_id=key_id,
            aws_secret_access_key=secret,
            region_name="auto",
            config=Config(
                signature_version="s3v4",
                # R2 does not implement every checksum that the SDK would add by itself.
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
                s3={"addressing_style": "path"},
                connect_timeout=10,
                read_timeout=60,
                retries={"mode": "standard", "max_attempts": 4},
                max_pool_connections=32,
            ),
        )

    @contextmanager
    def _explained(self) -> Iterator[None]:
        try:
            yield
        except ClientError as e:
            raise AgentError(self._reason(e)) from e
        except S3UploadFailedError as e:
            cause = e.__context__
            reason = self._reason(cause) if isinstance(cause, ClientError) else str(e)
            raise AgentError(reason) from e
        except BotoCoreError as e:
            raise AgentError(self._unreachable()) from e

    def _unreachable(self) -> str:
        return "Could not reach Cloudflare R2. Check the network connection and R2_ACCOUNT_ID."

    def _reason(self, e: ClientError) -> str:
        code = str(e.response.get("Error", {}).get("Code", ""))
        status = e.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if code == "NoSuchBucket":
            return f"The R2 bucket '{self._bucket}' does not exist. Create it or fix R2_BUCKET."
        if code in ("InvalidAccessKeyId", "SignatureDoesNotMatch", "Unauthorized") or status == 401:
            return "Cloudflare R2 rejected the keys. Check R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY."
        if status == 403:
            return (
                f"The R2 token may not use the bucket '{self._bucket}'. "
                "It needs the permission Object Read & Write for it."
            )
        return f"Cloudflare R2 error {code or status}."

    def put(self, key: str, data: bytes, content_type: str) -> None:
        with self._explained():
            self._s3.put_object(Bucket=self._bucket, Key=key, Body=data, ContentType=content_type)

    def put_file(self, key: str, path: Path, content_type: str) -> None:
        with self._explained():
            self._s3.upload_file(
                str(path), self._bucket, key, ExtraArgs={"ContentType": content_type}
            )

    def get(self, key: str) -> bytes | None:
        with self._explained():
            try:
                return self._s3.get_object(Bucket=self._bucket, Key=key)["Body"].read()
            except self._s3.exceptions.NoSuchKey:
                return None

    def list(self, prefix: str) -> list[str]:
        with self._explained():
            pages = self._s3.get_paginator("list_objects_v2").paginate(
                Bucket=self._bucket, Prefix=prefix
            )
            return sorted(o["Key"] for page in pages for o in page.get("Contents", []))

    def delete_prefix(self, prefix: str) -> None:
        if not prefix:
            raise ValueError("refusing to delete everything")
        # One by one: a bulk delete needs a checksum, and there are only a few files per video.
        for key in self.list(prefix):
            with self._explained():
                self._s3.delete_object(Bucket=self._bucket, Key=key)

    def url(self, key: str, download_name: str | None = None) -> str | None:
        params = {"Bucket": self._bucket, "Key": key}
        if download_name:
            params["ResponseContentDisposition"] = _disposition(download_name)
        return self._s3.generate_presigned_url("get_object", Params=params, ExpiresIn=LINK_SECONDS)

    def path(self, key: str) -> Path | None:
        return None

    def check(self) -> None:
        with self._explained():
            self._s3.list_objects_v2(Bucket=self._bucket, MaxKeys=1)


class DockerStore(R2Store):
    """The storage container of docker-compose.yml, which is started when it is not running."""

    kind = "docker"
    BUCKET = "tutor"

    def __init__(self, endpoint: str | None = None):
        port = (os.environ.get("STORAGE_PORT") or "").strip() or "8421"
        # The keys in docker-compose.yml. Its port is open to this computer only.
        super().__init__(
            "", "manim-tutor", "manim-tutor-local", self.BUCKET,
            endpoint or f"http://127.0.0.1:{port}",
        )

    def _unreachable(self) -> str:
        return containers.unreachable("storage")

    def _reason(self, e: ClientError) -> str:
        code = e.response.get("Error", {}).get("Code") or "unknown"
        return f"The storage container answered with error {code}. See: docker compose logs storage"

    def check(self) -> None:
        containers.ensure("storage", "the R2 keys", self._answers)
        with self._explained():
            try:
                self._s3.head_bucket(Bucket=self._bucket)
            except ClientError as e:
                if e.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
                    raise
                self._s3.create_bucket(
                    Bucket=self._bucket, CreateBucketConfiguration={"LocationConstraint": "auto"}
                )

    def _answers(self) -> bool:
        try:
            self._s3.list_buckets()
        except ClientError:
            return True  # it is there; the next request explains what is wrong
        except BotoCoreError:
            return False
        return True


class LocalStore(Store):
    """A plain folder, for a computer without Docker (STORAGE=folder) and for tests."""

    kind = "folder"

    def __init__(self, root: Path):
        self._root = root.resolve()

    def _file(self, key: str) -> Path:
        path = (self._root / key).resolve()
        if path == self._root or not path.is_relative_to(self._root):
            raise ValueError(f"bad key: {key!r}")
        return path

    def _write(self, key: str, chunks: Iterator[bytes]) -> None:
        path = self._file(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written next to its final place and then renamed, so readers never see half a file.
        handle, name = tempfile.mkstemp(dir=path.parent, prefix=".part-")
        try:
            with os.fdopen(handle, "wb") as out:
                for chunk in chunks:
                    out.write(chunk)
            os.replace(name, path)
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self._write(key, iter([data]))

    def put_file(self, key: str, path: Path, content_type: str) -> None:
        with path.open("rb") as source:
            self._write(key, iter(lambda: source.read(1 << 20), b""))

    def get(self, key: str) -> bytes | None:
        try:
            return self._file(key).read_bytes()
        except (FileNotFoundError, IsADirectoryError):
            return None

    def list(self, prefix: str) -> list[str]:
        # Search only the deepest folder that the prefix names.
        folder = self._file(prefix.rpartition("/")[0]) if "/" in prefix else self._root
        keys = (
            p.relative_to(self._root).as_posix()
            for p in folder.rglob("*")
            if p.is_file() and not p.name.startswith(".")
        )
        return sorted(k for k in keys if k.startswith(prefix))

    def delete_prefix(self, prefix: str) -> None:
        if not prefix:
            raise ValueError("refusing to delete everything")
        for key in self.list(prefix):
            path = self._file(key)
            path.unlink(missing_ok=True)
            for folder in path.parents:
                if folder == self._root:
                    break
                try:
                    folder.rmdir()
                except OSError:  # not empty
                    break

    def url(self, key: str, download_name: str | None = None) -> str | None:
        return None

    def path(self, key: str) -> Path | None:
        path = self._file(key)
        return path if path.is_file() else None

    def check(self) -> None:
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=self._root):
                pass
        except OSError as e:
            raise AgentError(f"Cannot write to the folder {self._root}: {e.strerror}.") from e


def fallback_store() -> Store:
    """What is used without R2."""
    if (os.environ.get("STORAGE") or "").strip() == "folder":
        return LocalStore(ROOT / "data")
    return DockerStore()


def make_store() -> Store:
    """R2 if its keys are set, otherwise the storage container."""
    values = {name: (os.environ.get(name) or "").strip() for name in R2_KEYS}
    missing = [name for name, value in values.items() if not value]
    if len(missing) == len(R2_KEYS):
        return fallback_store()
    if missing:
        raise AgentError(f"Cloudflare R2 is only partly set up. Add {', '.join(missing)} to .env.")
    endpoint = (os.environ.get("R2_ENDPOINT_URL") or "").strip() or None
    return R2Store(*(values[name] for name in R2_KEYS), endpoint)
