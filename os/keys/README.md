# Update signing keys

Every `.pub` file here is a public key that CLOAK images trust for updates
(they're copied to `/etc/cloak/update-keys/`). Only updates signed with the matching
private key can be installed.

Make yours once, on your own computer:

    python3 tools/cloak-release.py keygen --out ~/cloak-keys

Then copy `cloak-signing-key.pub` here and commit it. Keep `cloak-signing-key.pem`
secret: store it in a password manager, and add it to your GitHub repository as the
Actions secret `CLOAK_SIGNING_KEY` so GitHub can sign updates for you. Never commit it.
