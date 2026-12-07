"""Génère les stubs gRPC depuis le contrat du dépôt avant l'import de l'application (dans l'image, le Dockerfile le fait).
Dossier temporaire : le code généré n'est jamais déposé dans le dépôt."""
import atexit
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROTO = Path(__file__).resolve().parents[4] / "contracts" / "proto"
GENERATED = Path(tempfile.mkdtemp(prefix="repairs-proto-"))
atexit.register(shutil.rmtree, GENERATED, ignore_errors=True)

subprocess.run([sys.executable, "-m", "grpc_tools.protoc", f"-I{PROTO}", f"--python_out={GENERATED}", f"--grpc_python_out={GENERATED}",
                "inventory/v1/inventory.proto"], check=True)
sys.path.insert(0, str(GENERATED))
