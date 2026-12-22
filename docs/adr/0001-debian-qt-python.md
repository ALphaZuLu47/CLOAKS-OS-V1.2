# ADR 0001: Debian 13, Qt 6/QML shell, Python services

**Decision.** Base the OS on Debian 13 (trixie); write the touchscreen shell in Qt 6 QML;
write core services in Python with FastAPI.

**Why.** Debian supports both arm64 and amd64 with the same package names, so one
recipe builds for Pi 5 and mini PCs. QML gives smooth touch UI on the Pi's GPU without
a browser engine. Python is fast to develop and test for I/O-bound services; anything
that turns out CPU-bound (audio, wake word) will be a separate native process.

**Trade-offs.** Python start-up and memory are higher than Go or Rust (cloakd uses
roughly 60–80 MB). Acceptable on 8–16 GB hardware; revisit if a smaller board is chosen.
