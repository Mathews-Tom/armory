"""Install the pinned ELK layout engine into a per-user cache.

`elkjs` is one 1.6 MB JavaScript file, too large to commit here. This downloads
the pinned npm release, checks it against its published digest, and keeps only
the bundle and its license. Bumping the version is a reviewed change to the
three constants below; renders never use the network.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import os
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ELKJS_VERSION = "0.12.2"
ELKJS_TARBALL_SHA512 = "YC42gyUwsOeKWB/EVTr1abEnNhDEoz+qeLshCBufNW0qrJPcxk+/s1lih4Sbke4BOgjficJGvJ2D9jL/QTC/ew=="
ELKJS_BUNDLE_SHA256 = "f17e0d78eb2b7262907c4503376399f75a4c6e78cfbc6ad677c94a3def5cd54c"
ELKJS_URL = f"https://registry.npmjs.org/elkjs/-/elkjs-{ELKJS_VERSION}.tgz"
INSTALL_COMMAND = "python3 -m engine.fetch_layout"

_BUNDLE_MEMBER = "package/lib/elk.bundled.js"
_LICENSE_MEMBER = "package/LICENSE.md"


class LayoutEngineDownloadError(RuntimeError):
    """The published archive did not match its pinned digest or contents."""


def bundle_path() -> Path:
    """Return where the pinned layout engine lives for this user."""
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    return (
        base / "armory" / "layout-engine" / f"elkjs-{ELKJS_VERSION}" / "elk.bundled.js"
    )


def is_verified(path: Path) -> bool:
    """Check that the cached engine is byte-for-byte the pinned release.

    A missing or unreadable file is not verified, so callers replace or report it.
    """
    try:
        payload = path.read_bytes()
    except OSError:
        return False
    return hashlib.sha256(payload).hexdigest() == ELKJS_BUNDLE_SHA256


def _read_member(archive: tarfile.TarFile, name: str) -> bytes:
    member = archive.extractfile(name)
    if member is None:
        raise LayoutEngineDownloadError(f"{name} is not a file in the elkjs archive")
    return member.read()


def _write_atomically(path: Path, payload: bytes) -> None:
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def install(archive_bytes: bytes, path: Path) -> None:
    """Verify one npm archive and keep its bundle and license."""
    digest = base64.b64encode(hashlib.sha512(archive_bytes).digest()).decode()
    if digest != ELKJS_TARBALL_SHA512:
        raise LayoutEngineDownloadError(
            f"elkjs {ELKJS_VERSION} archive digest mismatch: got sha512-{digest}"
        )
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as archive:
        bundle = _read_member(archive, _BUNDLE_MEMBER)
        license_text = _read_member(archive, _LICENSE_MEMBER)
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_atomically(path.with_name("LICENSE.md"), license_text)
    _write_atomically(path, bundle)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    path = bundle_path()
    if is_verified(path):
        print(f"elkjs {ELKJS_VERSION}: already installed at {path}")
        return 0
    try:
        with urllib.request.urlopen(ELKJS_URL, timeout=60) as response:
            install(response.read(), path)
    except (OSError, LayoutEngineDownloadError) as exc:
        print(f"error: could not install elkjs {ELKJS_VERSION}: {exc}", file=sys.stderr)
        return 1
    print(f"elkjs {ELKJS_VERSION}: installed at {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
