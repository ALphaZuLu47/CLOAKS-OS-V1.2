"""The running CLOAK version. Update bundles write cloak/VERSION; a source checkout is 0.1.0."""
from pathlib import Path

try:
    VERSION = (Path(__file__).with_name("VERSION")).read_text().strip() or "0.1.0"
except OSError:
    VERSION = "0.1.0"
