"""Write and check the updater's release metadata (``latest.json``).

    python desktop/scripts/update_manifest.py write --version 1.2.0 \\
        --installer UntitledUniTutor_1.2.0_x64-setup.exe --url-base URL --out latest.json
    python desktop/scripts/update_manifest.py verify latest.json --pubkey KEY \\
        --installer UntitledUniTutor_1.2.0_x64-setup.exe [--version 1.2.0] [--url-base URL]

``write`` reads the installer's ``.sig`` file (made by ``tauri build`` when it signs for
the updater) and writes the static JSON the Tauri updater reads (version, notes,
pub_date, platforms.windows-x86_64.{url, signature}).

``verify`` checks a manifest independently of Tauri before it is published: the
version and download URL are the expected ones, and the signature is a valid
minisign signature, by the given public key, of the exact installer bytes. It needs
the ``cryptography`` package (desktop/requirements-release.txt).
"""

import argparse
import base64
import hashlib
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

PLATFORM = "windows-x86_64"
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def write(version: str, installer: Path, url_base: str, notes: str) -> dict:
    if not SEMVER.match(version):
        raise SystemExit(f"Not a release version (X.Y.Z): {version}")
    signature = Path(f"{installer}.sig").read_text(encoding="utf-8").strip()
    return {
        "version": version,
        "notes": notes,
        "pub_date": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "platforms": {
            PLATFORM: {
                "signature": signature,
                "url": f"{url_base.rstrip('/')}/{installer.name}",
            }
        },
    }


def _decode_lines(text_b64: str) -> list[str]:
    return base64.b64decode(text_b64).decode("utf-8").splitlines()


def verify_signature(pubkey_b64: str, signature_b64: str, data: bytes) -> str:
    """Raise ValueError unless ``signature_b64`` (a Tauri ``.sig``) signs ``data``.

    Returns the signature's trusted comment (signed text such as the file name).
    """
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    key = base64.b64decode(_decode_lines(pubkey_b64)[1])
    if len(key) != 42 or key[:2] != b"Ed":
        raise ValueError("not a minisign public key")
    key_id, public = key[2:10], Ed25519PublicKey.from_public_bytes(key[10:])

    lines = _decode_lines(signature_b64)
    if len(lines) < 4 or not lines[2].startswith("trusted comment: "):
        raise ValueError("not a minisign signature")
    sig = base64.b64decode(lines[1])
    if len(sig) != 74 or sig[2:10] != key_id:
        raise ValueError("signed with a different key")
    algorithm, signature = sig[:2], sig[10:]
    if algorithm == b"ED":
        message = hashlib.blake2b(data, digest_size=64).digest()
    elif algorithm == b"Ed":
        message = data
    else:
        raise ValueError("unknown signature algorithm")
    trusted_comment = lines[2].removeprefix("trusted comment: ").encode("utf-8")
    global_signature = base64.b64decode(lines[3])
    try:
        public.verify(signature, message)
        public.verify(global_signature, signature + trusted_comment)
    except InvalidSignature as error:
        raise ValueError("signature does not match") from error
    return trusted_comment.decode("utf-8")


def verify(manifest: dict, pubkey: str, installer: Path, version: str | None, url_base: str | None):
    problems = []
    if not SEMVER.match(str(manifest.get("version", ""))):
        problems.append(f"version is not X.Y.Z: {manifest.get('version')!r}")
    if version and manifest.get("version") != version:
        problems.append(f"version {manifest.get('version')!r} is not {version!r}")
    entry = manifest.get("platforms", {}).get(PLATFORM)
    if not entry:
        problems.append(f"no {PLATFORM} entry")
    else:
        expected_url = f"{url_base.rstrip('/')}/{installer.name}" if url_base else None
        if expected_url and entry.get("url") != expected_url:
            problems.append(f"url {entry.get('url')!r} is not {expected_url!r}")
        if not str(entry.get("url", "")).startswith("https://") and url_base is not None:
            problems.append("url is not https")
        try:
            comment = verify_signature(pubkey, entry.get("signature", ""), installer.read_bytes())
            print(f"signed: {comment}")
            # The app requires the signed version to equal the announced one.
            signed = dict(field.split(":", 1) for field in comment.split("\t") if ":" in field).get(
                "version"
            )
            if version and signed != version:
                problems.append(f"signed version {signed!r} is not {version!r}")
        except (ValueError, IndexError) as error:
            problems.append(f"signature: {error}")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    w = sub.add_parser("write")
    w.add_argument("--version", required=True)
    w.add_argument("--installer", type=Path, required=True)
    w.add_argument("--url-base", required=True)
    w.add_argument("--notes", default="")
    w.add_argument("--out", type=Path, required=True)
    v = sub.add_parser("verify")
    v.add_argument("manifest", type=Path)
    v.add_argument("--pubkey", required=True)
    v.add_argument("--installer", type=Path, required=True)
    v.add_argument("--version")
    v.add_argument("--url-base")
    args = parser.parse_args()

    if args.command == "write":
        manifest = write(args.version, args.installer, args.url_base, args.notes)
        args.out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.out} for {args.version}")
        return
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    problems = verify(manifest, args.pubkey, args.installer, args.version, args.url_base)
    for problem in problems:
        print(f"FAIL {problem}")
    if problems:
        sys.exit(1)
    version, name = manifest["version"], args.installer.name
    print(f"OK {args.manifest}: version {version}, signature valid for {name}")


if __name__ == "__main__":
    main()
