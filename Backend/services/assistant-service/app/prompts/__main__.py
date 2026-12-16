"""`python -m app.prompts` affiche le manifeste ; `python -m app.prompts <version>` le réécrit (après une modification d'un bloc)."""
import json
import sys

from . import manifest, write_manifest

print(json.dumps(write_manifest(sys.argv[1]) if len(sys.argv) > 1 else manifest(), indent=2, ensure_ascii=False))
