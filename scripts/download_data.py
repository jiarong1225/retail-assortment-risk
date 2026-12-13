"""Reproducible data acquisition script for dunnhumby *The Complete Journey*.

Downloads and extracts the two required unmodified CSV files (`product.csv` and
`transaction_data.csv`) into `data/raw/` (or a user-specified directory) from
Kaggle's official public dataset download API for
`frtgnn/dunnhumby-the-complete-journey`, or extracts them from a manually
downloaded `.zip` archive (from dunnhumby's official portal or Kaggle).

Features:
    - Uses Python standard library only (zero extra third-party dependencies).
    - Supports optional Kaggle API credentials via `KAGGLE_API_TOKEN`,
      `KAGGLE_USERNAME` + `KAGGLE_KEY`, or `~/.kaggle/kaggle.json` (while
      working without credentials when Kaggle serves public datasets openly).
    - Refuses to overwrite existing local files unless `--force` is passed.
    - Downloads into an isolated temporary directory so archives are not left
      behind in the repository unless explicitly requested.
    - Validates required CSV headers, row counts, byte sizes, and SHA-256
      checksums against the project's verified reference files.

Usage (Windows PowerShell):
    .venv\\Scripts\\python.exe scripts/download_data.py
    .venv\\Scripts\\python.exe scripts/download_data.py --verify-only
    .venv\\Scripts\\python.exe scripts/download_data.py --from-zip path\\to\\archive.zip
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import ssl
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from typing import Any


ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = ROOT_DIR / "data" / "raw"

DUNNHUMBY_PORTAL_URL = "https://www.dunnhumby.com/source-files/"
KAGGLE_DATASET_SLUG = "frtgnn/dunnhumby-the-complete-journey"
KAGGLE_DATASET_PAGE_URL = f"https://www.kaggle.com/datasets/{KAGGLE_DATASET_SLUG}"
KAGGLE_API_BASE_URL = f"https://www.kaggle.com/api/v1/datasets/download/{KAGGLE_DATASET_SLUG}"

CHUNK_SIZE = 1024 * 1024  # 1 MiB streaming chunks
ZIP_MAGIC = b"PK\x03\x04"

# Verified reference metadata for unmodified dunnhumby Complete Journey CSVs
REFERENCE_SPECS: dict[str, dict[str, Any]] = {
    "product.csv": {
        "expected_bytes": 6_429_896,
        "expected_rows": 92_353,
        "expected_sha256": "7ecbcec41e0f1e5a51b43a359965cc50dc5586a2b900a378b64032750fedc949",
        "required_columns": (
            "PRODUCT_ID",
            "DEPARTMENT",
            "COMMODITY_DESC",
            "SUB_COMMODITY_DESC",
            "BRAND",
            "CURR_SIZE_OF_PRODUCT",
        ),
    },
    "transaction_data.csv": {
        "expected_bytes": 141_742_346,
        "expected_rows": 2_595_732,
        "expected_sha256": "3a685c0729cef664d634486189f774518b84f53cde7cbf701a5963238692b476",
        "required_columns": (
            "household_key",
            "BASKET_ID",
            "PRODUCT_ID",
            "QUANTITY",
            "SALES_VALUE",
            "DAY",
            "WEEK_NO",
        ),
    },
}


def resolve_kaggle_auth_headers() -> tuple[dict[str, str], str]:
    """Build optional Kaggle HTTP authorization headers from local credentials.

    Credential lookup order (never prints or logs secret values):
        1. `KAGGLE_API_TOKEN` environment variable (Bearer token)
        2. `KAGGLE_USERNAME` and `KAGGLE_KEY` environment variables (Basic Auth)
        3. `<KAGGLE_CONFIG_DIR>/kaggle.json` or `~/.kaggle/kaggle.json` (Basic Auth)
        4. Unauthenticated public request (fallback)
    """
    headers: dict[str, str] = {"User-Agent": "retail-assortment-risk-downloader/1.0"}

    api_token = os.environ.get("KAGGLE_API_TOKEN", "").strip()
    if api_token:
        headers["Authorization"] = f"Bearer {api_token}"
        return headers, "env:KAGGLE_API_TOKEN"

    env_user = os.environ.get("KAGGLE_USERNAME", "").strip()
    env_key = os.environ.get("KAGGLE_KEY", "").strip()
    if env_user and env_key:
        token = base64.b64encode(f"{env_user}:{env_key}".encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {token}"
        return headers, "env:KAGGLE_USERNAME/KAGGLE_KEY"

    config_dir = os.environ.get("KAGGLE_CONFIG_DIR", "").strip()
    kaggle_json = (
        Path(config_dir) / "kaggle.json"
        if config_dir
        else Path.home() / ".kaggle" / "kaggle.json"
    )
    if kaggle_json.is_file():
        try:
            payload = json.loads(kaggle_json.read_text(encoding="utf-8"))
            user = str(payload.get("username", "")).strip()
            key = str(payload.get("key", "")).strip()
            if user and key:
                token = base64.b64encode(f"{user}:{key}".encode("utf-8")).decode("ascii")
                headers["Authorization"] = f"Basic {token}"
                return headers, "file:kaggle.json"
        except (OSError, json.JSONDecodeError) as exc:
            print(
                f"Warning: Ignoring unreadable Kaggle credentials file ({exc.__class__.__name__}).",
                file=sys.stderr,
            )

    return headers, "unauthenticated (public Kaggle dataset)"


def compute_sha256(path: Path) -> str:
    """Compute lowercase hexadecimal SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def inspect_csv(path: Path) -> dict[str, Any]:
    """Inspect byte size, SHA-256, header columns, and data-row count of a CSV."""
    size_bytes = path.stat().st_size
    sha256_hex = compute_sha256(path)
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, [])
        row_count = sum(1 for _ in reader)
    return {
        "path": str(path),
        "size_bytes": size_bytes,
        "sha256": sha256_hex,
        "columns": header,
        "row_count": row_count,
    }


def validate_directory(
    output_dir: Path,
    *,
    compare_dir: Path | None = None,
    strict_checksum: bool = False,
) -> tuple[bool, list[str]]:
    """Validate `product.csv` and `transaction_data.csv` inside `output_dir`."""
    messages: list[str] = []
    all_ok = True

    for filename, spec in REFERENCE_SPECS.items():
        target = output_dir / filename
        if not target.is_file():
            all_ok = False
            messages.append(f"[FAIL] {filename}: missing at {target}")
            continue

        info = inspect_csv(target)
        missing_cols = [c for c in spec["required_columns"] if c not in info["columns"]]
        rows_ok = info["row_count"] == spec["expected_rows"]
        size_ok = info["size_bytes"] == spec["expected_bytes"]
        sha_ok = info["sha256"] == spec["expected_sha256"]

        if missing_cols or not rows_ok:
            all_ok = False
        if strict_checksum and not (size_ok and sha_ok):
            all_ok = False

        status = "PASS" if (not missing_cols and rows_ok and (not strict_checksum or (size_ok and sha_ok))) else "FAIL"
        messages.append(
            f"[{status}] {filename}: rows={info['row_count']:,} (expected {spec['expected_rows']:,}), "
            f"bytes={info['size_bytes']:,} (expected {spec['expected_bytes']:,}), "
            f"sha256_match={sha_ok}, missing_cols={missing_cols}"
        )
        if not sha_ok:
            messages.append(
                f"       observed sha256={info['sha256']} | reference sha256={spec['expected_sha256']}"
            )

        if compare_dir is not None:
            ref_path = compare_dir / filename
            if not ref_path.is_file():
                all_ok = False
                messages.append(f"[FAIL] Reference file missing at {ref_path}")
            else:
                ref_info = inspect_csv(ref_path)
                exact_match = (
                    info["size_bytes"] == ref_info["size_bytes"]
                    and info["sha256"] == ref_info["sha256"]
                    and info["row_count"] == ref_info["row_count"]
                    and info["columns"] == ref_info["columns"]
                )
                if not exact_match:
                    all_ok = False
                messages.append(
                    f"[{'PASS' if exact_match else 'FAIL'}] Comparison vs. local reference {filename}: "
                    f"exact_byte_and_sha256_match={exact_match}"
                )

    return all_ok, messages


def _build_ssl_context() -> ssl.SSLContext:
    """Create a verified TLS context respecting standard CA env vars, then certifi."""
    for env_var in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        ca_path = os.environ.get(env_var, "").strip()
        if ca_path and Path(ca_path).is_file():
            return ssl.create_default_context(cafile=ca_path)
    try:
        import certifi  # type: ignore[import-not-found]

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _download_url_to_file(
    url: str,
    dest_path: Path,
    headers: dict[str, str],
    timeout: int = 60,
) -> int:
    """Stream an HTTP(S) resource to `dest_path` and return total bytes written.

    Uses `requests` when available (standard proxy and CA-bundle support) and falls
    back cleanly to Python's stdlib `urllib.request`.
    """
    try:
        import requests  # type: ignore[import-untyped]
    except ImportError:
        requests = None

    total_written = 0
    if requests is not None:
        with requests.get(
            url,
            headers=headers,
            stream=True,
            allow_redirects=True,
            timeout=timeout,
        ) as resp:
            if resp.status_code >= 400:
                raise urllib.error.HTTPError(
                    url=resp.url,
                    code=resp.status_code,
                    msg=resp.reason or "HTTP Error",
                    hdrs=resp.headers,
                    fp=None,
                )
            with dest_path.open("wb") as out_fh:
                for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                    if chunk:
                        out_fh.write(chunk)
                        total_written += len(chunk)
        return total_written

    req = urllib.request.Request(url, headers=headers, method="GET")
    ssl_ctx = _build_ssl_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ssl_ctx) as resp, dest_path.open("wb") as out_fh:
        while True:
            chunk = resp.read(CHUNK_SIZE)
            if not chunk:
                break
            out_fh.write(chunk)
            total_written += len(chunk)
    return total_written


def _extract_member_from_zip(
    zip_path: Path,
    target_filename: str,
    dest_path: Path,
) -> bool:
    """Safely extract exact basename `target_filename` from `zip_path` to `dest_path`."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        matches = [
            info
            for info in zf.infolist()
            if not info.is_dir() and Path(info.filename).name.lower() == target_filename.lower()
        ]
        if not matches:
            return False
        member = matches[0]
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=dest_path.parent,
            prefix=f".{target_filename}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_fh:
            tmp_path = Path(tmp_fh.name)
            try:
                with zf.open(member, "r") as src_fh:
                    shutil.copyfileobj(src_fh, tmp_fh, length=CHUNK_SIZE)
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise
        os.replace(tmp_path, dest_path)
        return True


def _is_zip_file(path: Path) -> bool:
    """Check whether `path` begins with standard ZIP magic bytes."""
    with path.open("rb") as fh:
        return fh.read(4) == ZIP_MAGIC


def acquire_from_local_zip(
    zip_path: Path,
    output_dir: Path,
    *,
    force: bool = False,
) -> None:
    """Extract required CSV files from a manually downloaded local `.zip` archive."""
    if not zip_path.is_file():
        raise FileNotFoundError(f"Archive not found: {zip_path}")
    if not zipfile.is_zipfile(zip_path):
        raise ValueError(f"File is not a valid ZIP archive: {zip_path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    for filename in REFERENCE_SPECS:
        dest = output_dir / filename
        if dest.exists() and not force:
            print(f"[SKIP] {dest} already exists (use --force to overwrite).")
            continue
        found = _extract_member_from_zip(zip_path, filename, dest)
        if not found:
            raise FileNotFoundError(
                f"Required file '{filename}' was not found inside archive: {zip_path}"
            )
        print(f"[OK] Extracted {filename} ({dest.stat().st_size:,} bytes) -> {dest}")


def acquire_from_kaggle_api(
    output_dir: Path,
    *,
    force: bool = False,
    full_archive: bool = False,
    timeout: int = 120,
) -> None:
    """Download required CSV files from Kaggle's official dataset download API."""
    output_dir.mkdir(parents=True, exist_ok=True)
    needed = [
        fname
        for fname in REFERENCE_SPECS
        if force or not (output_dir / fname).exists()
    ]
    if not needed:
        print(
            f"[SKIP] Both required CSV files already exist in {output_dir}. "
            "Pass --force to re-download into this directory."
        )
        return

    headers, auth_mode = resolve_kaggle_auth_headers()
    print(f"Source: Kaggle official dataset API ({KAGGLE_DATASET_PAGE_URL})")
    print(f"Auth mode: {auth_mode}")

    with tempfile.TemporaryDirectory(prefix="dunnhumby_download_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        if full_archive:
            archive_path = tmp_dir / "complete_journey.zip"
            print(f"Downloading full dataset archive from {KAGGLE_API_BASE_URL} ...")
            written = _download_url_to_file(KAGGLE_API_BASE_URL, archive_path, headers, timeout=timeout)
            print(f"Downloaded archive ({written:,} bytes). Extracting required CSVs...")
            acquire_from_local_zip(archive_path, output_dir, force=force)
            return

        for filename in needed:
            url = f"{KAGGLE_API_BASE_URL}/{filename}"
            raw_download = tmp_dir / f"{filename}.download"
            print(f"Downloading {filename} from {url} ...")
            written = _download_url_to_file(url, raw_download, headers, timeout=timeout)
            dest = output_dir / filename
            if _is_zip_file(raw_download):
                extracted = _extract_member_from_zip(raw_download, filename, dest)
                if not extracted:
                    raise RuntimeError(
                        f"Downloaded ZIP from {url} did not contain '{filename}'."
                    )
                print(
                    f"[OK] Downloaded ({written:,} bytes compressed) and extracted "
                    f"{filename} ({dest.stat().st_size:,} bytes) -> {dest}"
                )
            else:
                shutil.move(str(raw_download), str(dest))
                print(f"[OK] Downloaded {filename} ({dest.stat().st_size:,} bytes) -> {dest}")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Acquire and validate product.csv and transaction_data.csv from "
            "dunnhumby's The Complete Journey dataset."
        )
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Destination directory for CSV files (default: data/raw).",
    )
    parser.add_argument(
        "--from-zip",
        type=Path,
        default=None,
        help="Extract product.csv and transaction_data.csv from a manually downloaded ZIP archive.",
    )
    parser.add_argument(
        "--full-archive",
        action="store_true",
        help="Download the full Kaggle dataset ZIP (~124 MiB) instead of per-file archives (~25 MiB).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing CSV files in --output-dir if already present.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Skip downloading and only validate existing CSV files in --output-dir.",
    )
    parser.add_argument(
        "--compare-dir",
        type=Path,
        default=None,
        help="Optional reference directory containing local CSVs to verify byte-for-byte SHA-256 parity.",
    )
    parser.add_argument(
        "--strict-checksum",
        action="store_true",
        help="Fail validation if byte size or SHA-256 differs from the verified reference digest.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=120,
        help="Per-file HTTP socket timeout in seconds (default: 120).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    output_dir: Path = args.output_dir.resolve()
    compare_dir: Path | None = args.compare_dir.resolve() if args.compare_dir is not None else None

    try:
        if not args.verify_only:
            if args.from_zip is not None:
                acquire_from_local_zip(args.from_zip.resolve(), output_dir, force=args.force)
            else:
                acquire_from_kaggle_api(
                    output_dir,
                    force=args.force,
                    full_archive=args.full_archive,
                    timeout=args.timeout,
                )
    except urllib.error.HTTPError as exc:
        print(f"ERROR: HTTP {exc.code} ({exc.reason}) while downloading dataset.", file=sys.stderr)
        if exc.code in (401, 403):
            print(
                "\nAuthentication may be required by Kaggle from your network. Configure credentials via:\n"
                "  1) Place your Kaggle API token at ~/.kaggle/kaggle.json (or set KAGGLE_USERNAME & KAGGLE_KEY / KAGGLE_API_TOKEN), OR\n"
                f"  2) Download manually from {KAGGLE_DATASET_PAGE_URL} or {DUNNHUMBY_PORTAL_URL}\n"
                "     and run: python scripts/download_data.py --from-zip <path-to-archive.zip>",
                file=sys.stderr,
            )
        return 1
    except Exception as exc:
        print(f"ERROR: Dataset acquisition failed: {exc}", file=sys.stderr)
        print(
            f"Manual fallback: download from {DUNNHUMBY_PORTAL_URL} or {KAGGLE_DATASET_PAGE_URL}, "
            f"then extract product.csv and transaction_data.csv into {output_dir}.",
            file=sys.stderr,
        )
        return 1

    print("\nValidating CSV schema, row counts, and checksums...")
    ok, messages = validate_directory(
        output_dir,
        compare_dir=compare_dir,
        strict_checksum=args.strict_checksum,
    )
    for line in messages:
        print(line)

    if not ok:
        print("\nValidation FAILED. See diagnostics above.", file=sys.stderr)
        return 1

    print("\nDataset verification PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
