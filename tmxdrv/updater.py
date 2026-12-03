"""Update checker/installer backed by the CodeRebelsAlliance CDN.

The CDN catalog exposes ``/list?source=cra-apps&package=...`` and mirrors
GitHub release assets.  Releases are resolved from the repository tags by the
CDN itself, so publishing a new GitHub release is enough for the app to see it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import __version__

CDN_BASE = os.environ.get("TMX_CDN_BASE", "https://cdn.by-cra.net")
SOURCE = "cra-apps"
PACKAGE = "tmx-force-feedback-driver"
CHECKSUM_SUFFIX = "-SHA256SUMS.txt"
USER_AGENT = f"tmx-control/{__version__}"


class UpdateError(RuntimeError):
    """An update check, download or install failed."""


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    file: str
    url: str
    checksums_url: str | None = None
    original_url: str | None = None
    checksums_original_url: str | None = None


def _fetch_json(url: str, timeout: float = 8.0):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def _fetch_text(url: str, timeout: float = 15.0) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", "replace")


def version_key(version: str) -> tuple[int, ...]:
    """Turn ``1.2.3``/``1.2.3-rc1`` into a comparable tuple."""

    parts = re.split(r"[.+-]", version.lstrip("v"))
    numbers: list[int] = []
    for part in parts:
        match = re.match(r"(\d+)", part)
        if not match:
            break
        numbers.append(int(match.group(1)))
    while len(numbers) < 3:
        numbers.append(0)
    return tuple(numbers)


def _absolute_url(entry: dict, base_url: str) -> str | None:
    url = entry.get("url") or ""
    if url.startswith("./"):
        return urllib.parse.urljoin(base_url.rstrip("/") + "/", url[2:])
    if url.startswith("http"):
        return url
    original = entry.get("original_file_url")
    if original:
        return original
    return None


def select_update(
    files: dict,
    current_version: str = __version__,
    *,
    base_url: str = CDN_BASE,
    platform: str = "linux",
    architecture: str = "x64",
) -> UpdateInfo | None:
    """Pick the newest Linux x64 tarball newer than *current_version*.

    ``files`` is the ``files`` object from the CDN ``/list`` response.  The
    function is pure so it can be unit-tested without network access.
    """

    candidates: dict[str, dict] = {}
    for entry in files.values():
        if not isinstance(entry, dict):
            continue
        if entry.get("platform") != platform:
            continue
        if entry.get("architecture") != architecture:
            continue
        file_name = str(entry.get("file") or "")
        if not file_name.endswith(".tar.gz"):
            continue
        version = str(entry.get("version") or "")
        if not version:
            continue
        if version_key(version) <= version_key(current_version):
            continue
        previous = candidates.get(version)
        if previous is None or entry.get("available") and not previous.get("available"):
            candidates[version] = entry

    if not candidates:
        return None

    version = max(candidates, key=version_key)
    chosen = candidates[version]
    chosen_file = str(chosen["file"])
    checksum_entry = None
    for entry in files.values():
        if not isinstance(entry, dict):
            continue
        if entry.get("version") != version:
            continue
        if str(entry.get("file") or "").endswith(CHECKSUM_SUFFIX):
            checksum_entry = entry
            break

    return UpdateInfo(
        version=version,
        file=chosen_file,
        url=_absolute_url(chosen, base_url) or "",
        checksums_url=_absolute_url(checksum_entry, base_url) if checksum_entry else None,
        original_url=chosen.get("original_file_url"),
        checksums_original_url=(
            checksum_entry.get("original_file_url") if checksum_entry else None
        ),
    )


def check_for_update(
    current_version: str = __version__,
    *,
    base_url: str = CDN_BASE,
    timeout: float = 8.0,
) -> UpdateInfo | None:
    query = urllib.parse.urlencode(
        {"source": SOURCE, "package": PACKAGE, "category": "files"}
    )
    data = _fetch_json(f"{base_url.rstrip('/')}/list?{query}", timeout=timeout)
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        raise UpdateError("CDN returned an unexpected response")
    return select_update(files, current_version, base_url=base_url)


def _parse_checksums(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        digest, name = parts
        result[name.lstrip("*")] = digest.lower()
    return result


def _download(url: str, destination: Path, timeout: float = 120.0) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response, destination.open(
        "wb"
    ) as output:
        shutil.copyfileobj(response, output, length=1024 * 1024)


def _fetch_checksums(info: UpdateInfo) -> dict[str, str]:
    urls = [url for url in (info.checksums_url, info.checksums_original_url) if url]
    last_error: Exception | None = None
    for url in urls:
        try:
            return _parse_checksums(_fetch_text(url))
        except (OSError, urllib.error.URLError) as exc:
            last_error = exc
    raise UpdateError(f"could not fetch SHA256SUMS: {last_error}")


def download_update(
    info: UpdateInfo,
    destination: Path,
    *,
    timeout: float = 120.0,
) -> Path:
    """Download and SHA-256 verify the release tarball."""

    checksums = _fetch_checksums(info)
    expected = checksums.get(info.file)
    if not expected:
        raise UpdateError(f"no SHA-256 entry for {info.file}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    urls = [url for url in (info.url, info.original_url) if url]
    last_error: Exception | None = None
    for url in urls:
        try:
            _download(url, destination, timeout=timeout)
            break
        except (OSError, urllib.error.URLError) as exc:
            last_error = exc
    else:
        raise UpdateError(f"download failed: {last_error}")

    digest = hashlib.sha256()
    with destination.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest()
    if actual != expected:
        destination.unlink(missing_ok=True)
        raise UpdateError(
            f"SHA-256 mismatch for {info.file}: expected {expected}, got {actual}"
        )
    return destination


def _safe_extract(archive: Path, destination: Path) -> None:
    with tarfile.open(archive, "r:gz") as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(destination, filter="data")
            return
        root = destination.resolve()
        for member in tar.getmembers():
            target = (destination / member.name).resolve()
            if not str(target).startswith(str(root) + os.sep) and target != root:
                raise UpdateError(f"unsafe archive member: {member.name}")
        tar.extractall(destination)


def install_mode() -> str:
    """Return ``system`` for /usr or /usr/local installs, else ``user``."""

    location = str(Path(__file__).resolve())
    if "/usr/lib/tmx-driver" in location or "/usr/local/lib/tmx-driver" in location:
        return "system"
    return "user"


def install_update(
    info: UpdateInfo,
    *,
    mode: str | None = None,
    base_url: str = CDN_BASE,
) -> str:
    """Download, verify and run the packaged installer in update mode."""

    mode = mode or install_mode()
    with tempfile.TemporaryDirectory(prefix="tmx-update-") as temp:
        temp_path = Path(temp)
        archive = download_update(info, temp_path / info.file)
        extract_dir = temp_path / "extract"
        extract_dir.mkdir()
        _safe_extract(archive, extract_dir)

        installers = list(extract_dir.glob("*/install.sh")) or list(
            extract_dir.glob("install.sh")
        )
        if not installers:
            raise UpdateError("update archive does not contain install.sh")
        installer = installers[0]

        if mode == "system":
            command = [str(installer), "--update", "--system", "--yes"]
            if os.geteuid() != 0:
                pkexec = shutil.which("pkexec")
                if not pkexec:
                    raise UpdateError(
                        "system update needs root, but pkexec is not available"
                    )
                command = [pkexec, *command]
        else:
            command = [str(installer), "--update", "--user", "--yes"]

        process = subprocess.run(
            command,
            cwd=str(installer.parent),
            capture_output=True,
            text=True,
            timeout=300,
        )
        output = (process.stdout or "") + (process.stderr or "")
        if process.returncode != 0:
            raise UpdateError(
                f"installer exited with {process.returncode}:\n{output.strip()}"
            )
        return output.strip()
