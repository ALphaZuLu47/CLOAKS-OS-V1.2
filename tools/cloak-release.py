#!/usr/bin/env python3
"""Make and send CLOAK updates.

  cloak-release.py keygen  [--out DIR]
      Make your signing key. Keep cloak-signing-key.pem secret (a password manager or
      a GitHub Actions secret). Put cloak-signing-key.pub in os/keys/ so new images
      trust it.

  cloak-release.py build   --version 0.1.12 --key cloak-signing-key.pem [--notes "…"] [--apt pkg …] [--out dist]
      Package this repository as dist/cloak-0.1.12.cloakupdate, signed.

  cloak-release.py channel dist/cloak-0.1.12.cloakupdate --url https://…/cloak-0.1.12.cloakupdate [--out dist/latest.json]
      Write the latest.json that devices check.

  cloak-release.py push    dist/cloak-0.1.12.cloakupdate --device http://127.0.0.1:8470 --token TOKEN
      Send an update straight to one CLOAK (it still checks the signature). CLOAK's
      main API only listens on the device itself, so run this ON the device, or through
      an SSH tunnel to a developer image:  ssh -L 8470:127.0.0.1:8470 cloak@cloak.local
      The token is an admin token from Settings › Developer › Access tokens.
      Away from home, use the update channel instead: the device fetches updates itself.
"""
import argparse
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "services"))
from cloak import update_core as uc  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen")
    k.add_argument("--out", default=".")
    b = sub.add_parser("build")
    b.add_argument("--version", required=True)
    b.add_argument("--key", help="private key file; or set CLOAK_SIGNING_KEY to its contents")
    b.add_argument("--notes", default="")
    b.add_argument("--apt", nargs="*", default=[])
    b.add_argument("--min-version", default="0.1.0")
    b.add_argument("--out", default="dist")
    c = sub.add_parser("channel")
    c.add_argument("bundle")
    c.add_argument("--url", required=True)
    c.add_argument("--out", default="dist/latest.json")
    p = sub.add_parser("push")
    p.add_argument("bundle")
    p.add_argument("--device", required=True)
    p.add_argument("--token", default=os.environ.get("CLOAK_TOKEN", ""))
    a = ap.parse_args()

    try:
        if a.cmd == "keygen":
            out = Path(a.out)
            out.mkdir(parents=True, exist_ok=True)
            pem_f, pub_f = out / "cloak-signing-key.pem", out / "cloak-signing-key.pub"
            if pem_f.exists():
                print(f"{pem_f} already exists; not overwriting it.", file=sys.stderr)
                return 1
            pem, pub = uc.generate_key()
            fd = os.open(pem_f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(pem)
            pub_f.write_text(pub + "\n")
            print(f"Private key: {pem_f}  (keep it secret, never commit it)\nPublic key:  {pub_f}  (copy to os/keys/ and commit)")
        elif a.cmd == "build":
            pem = os.environ.get("CLOAK_SIGNING_KEY", "").encode() or Path(a.key or "").read_bytes()
            out = uc.build_bundle(REPO, a.version, pem, Path(a.out), notes=a.notes, apt=a.apt, min_version=a.min_version)
            print(out)
        elif a.cmd == "channel":
            entry = uc.channel_entry(Path(a.bundle), a.url)
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_text(json.dumps(entry, indent=1))
            print(a.out)
        elif a.cmd == "push":
            import httpx
            if not a.token:
                print("Give an admin token with --token or CLOAK_TOKEN", file=sys.stderr)
                return 2
            m = uc.read_manifest(Path(a.bundle))
            with open(a.bundle, "rb") as f:
                r = httpx.post(a.device.rstrip("/") + "/api/v1/system/updates/upload", files={"file": (Path(a.bundle).name, f)},
                               headers={"Authorization": "Bearer " + a.token}, timeout=300)
            if r.status_code >= 400:
                print(f"The device said no: {r.status_code} {r.text}", file=sys.stderr)
                return 1
            print(f"Sent {m['version']}. CLOAK is installing it and will restart in a moment.")
    except (uc.UpdateError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
