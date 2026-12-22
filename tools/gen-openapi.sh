#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
PYTHONPATH=services python3 -c "
import json, tempfile; from pathlib import Path
from cloak.app import create_app; from cloak.common.config import Config
a = create_app(Config(data_dir=Path(tempfile.mkdtemp())))
Path('docs/api/openapi.json').write_text(json.dumps(a.openapi(), indent=2) + '\n')"
