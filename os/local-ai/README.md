# On-device AI

CLOAK can answer questions with an open-weight model that runs on the device itself.
Nothing you say leaves your home, there is no API key, and it keeps working with the
internet down. It is slower and less capable than Claude.

The model runs in llama.cpp's `llama-server`, which speaks the same OpenAI-style chat
API that `cloakd`'s `LocalProvider` uses. Tool calls (creating tasks, setting timers…)
go through exactly the same permission checks and confirmations as with Claude.

## Models

| Name | File | Download | Notes |
| --- | --- | --- | --- |
| `qwen3-1.7b` (default) | Qwen3-1.7B-Q8_0.gguf | 1.8 GB | Faster; good enough for short answers and simple tool use |
| `qwen3-4b` | Qwen3-4B-Q4_K_M.gguf | 2.5 GB | Better answers and tool use; slower |

Both are Qwen3 models under the Apache-2.0 licence, which allows commercial use.
Checksums are pinned in `models.txt` and every download is verified before use.

**Speed has not been measured yet.** As a rough expectation, not a measurement: a
Raspberry Pi 5 runs models of this size on its CPU at a few to around ten words per
second, so a short answer takes a few seconds. Measuring this on your Pi is part of
Milestone 1 testing.

## Install on the CLOAK device (recommended)

Building on the device tunes llama.cpp for the Pi 5's CPU. It needs internet once.

1. Get to a terminal on the device: switch to Desktop mode (Settings › Desktop mode)
   and open the terminal (Super+Enter), or use a keyboard on a developer image.
2. Copy this repository onto the device (USB stick or `git clone`).
3. Run, from the repository folder:

   ```sh
   sudo /usr/lib/cloak/local-ai/install.sh qwen3-1.7b
   ```

   This installs the build tools, compiles `llama-server` from llama.cpp release
   b13527 (about 10–20 minutes on a Pi 5, estimated), downloads the model and checks
   its SHA-256, and starts the `cloak-llm` service.
4. On the touchscreen: **Settings › Assistant › On this device**. The status line
   should read "Running · qwen3-1.7b".

To switch to the larger model later, run the script again with `qwen3-4b`.

## Bake it into an image instead

```sh
sudo os/image/build.sh amd64 cloak-amd64.tar --with-local-ai            # qwen3-1.7b
sudo os/image/build.sh arm64 cloak-arm64.tar --with-local-ai=qwen3-4b
```

The image build compiles portable code (it can't know the exact CPU), and building
arm64 on an x86-64 machine through emulation is slow. Building on the device is faster
and gives a quicker model.

## Use a computer on your home network instead

If you already run Ollama or llama.cpp on a faster computer at home, point CLOAK at it:
Settings › Assistant › On this device › Model server, for example
`http://192.168.1.20:11434/v1` for Ollama. CLOAK accepts only this device or private
(home-network) addresses here, so the "local" option can never send data to the
internet. Set the model name to the one that server offers (setting
`assistant.local_model`).

## How it's protected

- `cloak-llm` runs as its own user with no outbound network
  (`IPAddressDeny=any`, `IPAddressAllow=localhost`), a read-only model directory,
  no capabilities and an 8 GB memory cap.
- It listens on 127.0.0.1 only.
- Lower CPU priority (`Nice=5`, `CPUWeight=50`) keeps the touchscreen responsive while it thinks.

## Status

The `cloakd` side is tested (tool loop, malformed model output, confirmations, server
down, URL restrictions). The installer and service have **not yet been run**: building
llama.cpp in the development workspace was blocked, so the first real run will be on
your device. See DEVELOPMENT_STATUS.md.
