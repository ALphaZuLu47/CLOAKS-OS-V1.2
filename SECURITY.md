# Security model

## What is protected, and how

| Area | Mechanism | Where |
| --- | --- | --- |
| Network exposure | `cloakd` binds to 127.0.0.1 only. nftables drops all inbound traffic except replies, loopback, DHCP, ICMP and mDNS. | `common/config.py`, `os/overlay/etc/nftables.conf` |
| First-run takeover | `/auth/setup` works once, and only from the device itself. | `modules/identity.py` |
| PINs | scrypt (N=2^14, r=8, p=1) with a per-user salt; constant-time compare; lockout after 5 wrong PINs, doubling from 30 s. | `common/auth.py` |
| Tokens | 256-bit random; only SHA-256 hashes stored; 30-day expiry; revoked on sign-out; a role change narrows existing tokens at once. | `common/auth.py` |
| Permissions | Every route declares a scope; roles map to scopes; app/assistant tokens can be narrowed further. | `core.py`, `common/auth.py` |
| Assistant actions | Tools run as the signed-in user with that user's scopes. Deletions need on-screen confirmation. Tool results are size-limited before going to the provider. | `modules/assistant.py` |
| Credentials | API keys are encrypted with Fernet (AES-128-CBC + HMAC-SHA256); never returned by the API; never logged. | `common/vault.py` |
| Service isolation | `cloakd` runs as `cloak` with no capabilities, `ProtectSystem=strict`, `NoNewPrivileges`. polkit grants it only Wi-Fi management and time-zone changes. | `os/overlay/etc/systemd/system/cloakd.service`, `os/overlay/etc/polkit-1/rules.d/50-cloak.rules` |
| Logging | Access logs are off (URLs carry the WebSocket token); HTTP client logs are at WARNING (request URLs include the home location). | `__main__.py` |
| Wi-Fi passwords | Passed to NetworkManager through a 0600 file, not the command line. | `hal/__init__.py` |
| Image | Root account locked; no SSH server in release images. | `os/image/customize.sh` |
| On-device AI | `cloak-llm` runs as its own user, listens on localhost only, and has no outbound network (`IPAddressDeny=any`). The "local" provider URL must be this device or a private address. | `os/overlay/etc/systemd/system/cloak-llm.service`, `modules/system.py` |
| Wallpapers | Uploaded or USB photos are decoded, size-limited (15 MB, 80 MP), resized and re-encoded to JPEG, dropping metadata such as location. USB import accepts only paths under removable-media folders. Served only with a valid token. | `modules/system.py` |
| Wallpaper browser | Only three libraries are ever contacted, by https and by exact host name (Wikimedia, NASA images, Art Institute of Chicago), redirects included; previews go through cloakd; size caps; every picture is decoded and saved again as plain JPEG pixels. | `modules/wallpapers.py` |
| Live Home | The page is served on this device only and signs in with a one-time code that works for 60 seconds. The house file, movement history and camera pictures stay in cloakd's private folder; people, replay and cameras are for owners and adults. Cameras and radar modules must be at home-network addresses. | `modules/live.py`, `home/house.py` |
| Podcast feeds | Parsed with defusedxml (entity bombs and external entities refused), 15 MB cap, http(s) enclosures only; the device only ever plays URLs from feeds the household subscribed to. | `modules/media.py` |
| App launching | cloakd never runs programs in the session. The session agent accepts only the four known apps and https URLs from its queue. | `session_agent.py` |
| Google Chrome | Installed from Google's signed apt repository; if that has no build for the device's architecture yet, the script falls back to Google's HTTPS download and says it skipped repository signature checks. | `os/apps/install-chrome.sh` |
| AI-built extensions | Off by default; owner-only switch. AI output is only a proposal: install, enable, roll back and remove need the owner's PIN every time. Static checks and a trial import in a separate process before review. Extensions can't touch the base OS. Every install can be rolled back. | `extensions.py`, `modules/developer.py` |

Tests covering these: `tests/test_identity.py` (setup from network refused, lockout,
roles, tokens and PINs not stored in clear, vault key mode and encryption) and
`tests/test_assistant.py` (confirmation flow, provider errors surfaced).

## Known gaps (not production-ready yet)

These are deliberate Milestone 1 limits, tracked for Milestone 2 unless noted:

1. **Vault key on the same disk.** Anyone with the SD card or SSD can decrypt stored
   keys. Fix: encrypt `/data` with LUKS bound to a TPM or the Pi's OTP-derived key.
2. **No signed updates or secure boot yet.** RAUC with signed bundles and a recovery
   partition land in Milestone 2.
3. **WebSocket token in the URL.** Needed because QML WebSockets can't set headers.
   Mitigated by localhost-only binding and disabled access logs; replace with a
   short-lived ticket endpoint.
4. **Local processes are trusted.** Any process on the device can reach
   `127.0.0.1:8470`. Desktop-mode apps run as the same `cloak` user. Fix: a Unix
   socket with peer credentials for the shell, and sandboxed (Flatpak) apps with
   their own narrowed tokens (Milestone 6).
5. **Assistant conversation history** is kept in memory only, per user, last 20
   messages. Persistent "memory" with user review is Milestone 3.
6. **Prompt injection.** Text that reaches the cloud model (note bodies, event titles)
   could try to steer it. Mitigations now: scopes, confirmation for deletions. More to
   come with additional tools (e.g. door locks must always need confirmation).
7. **No rate limiting on the API** beyond PIN lockout.
8. **Extensions run inside CLOAK's processes.** An extension backend runs inside
   `cloakd` and a widget runs inside the shell. The static checks block the obvious
   routes (imports, files, `eval`, dunder access, raw network), but Python and QML
   cannot be fully sandboxed in-process, so a determined author could get around
   them. **The owner's review is the real control**, which is why installs always need
   the PIN and the review screen shows every line. Milestone 6 moves extension
   backends into separate unprivileged processes with their own narrow tokens. The
   widget API's blocked paths are enforced in the shell only, not by `cloakd`.
9. **Prompt injection into extension requests.** A request built from untrusted text
   could ask the AI for something harmful. The PIN-gated review is the defence: read
   the code before installing.

## Reporting

Until there is a public security contact, report issues privately to the repository
owner.

## Phones away from home

`services/cloak/link/` lets phones reach CLOAK from anywhere. It is **off** until an owner turns it on in
Settings › Phones.

**How it connects.** CLOAK and the phone both connect outwards (WSS) to several independent public message
relays (Nostr). No port is opened, and there is nothing at the house's address for a scanner to find.

**What protects it**
* End-to-end encryption with the Noise Protocol Framework, P-256, AES-256-GCM and SHA-256. Checked against
  another implementation in `tests/test_link.py`. Every session has fresh keys (forward secrecy), and a random
  shared key from pairing is mixed in as well.
* The phone's private key is made in the phone's browser as non-extractable: the app itself can't read it.
* Pairing needs the code on the CLOAK screen (100 random bits, 10 minutes, one use) **and** "Allow" on that
  screen, next to a number that must match the phone's. Everyone gets an alert when a phone is added.
* Forged, changed or repeated messages are dropped without an answer. Tested with relays that lose, repeat
  and tamper, and by replaying everything a relay ever saw.
* A phone reaches only the phone API, with its own limited permissions. Unlocking a door or opening a garage
  must first be allowed for that phone with an owner's PIN on the screen, and then needs the person's PIN each
  time; wrong PINs lock it for longer and longer. Such commands are never queued for later.
* Removing a phone ends its access at once and tells it to erase what it had saved.

**What a relay can see:** both IP addresses, times, sizes (padded) and random-looking addresses that change
daily. Not who, what or whose home. A relay can also refuse to deliver, so five are used at once and one that
stops delivering is replaced.

**What remains**
* The app is served from this repository's GitHub Pages, and updates from its releases. Whoever controls the
  GitHub account could publish a harmful app. Keep two-factor sign-in on for that account.
* An unlocked phone in someone else's hands can see the home and switch lights until it is removed (not open doors).
* CLOAK's own keys are on its disk; see the vault note above.
* It hasn't been audited by an outside security firm.
