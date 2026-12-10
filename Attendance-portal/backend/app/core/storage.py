# ==============================================================================
# Resolves the root directory used to store uploaded files on disk.
# Connected modules: os, pathlib.Path, UPLOAD_DIR environment variable.
# ==============================================================================

# Standard library OS and path utilities
import os
from pathlib import Path


# Resolve BACKEND_ROOT and anchor relative UPLOAD_DIR paths under it
BACKEND_ROOT = Path(__file__).resolve().parents[2]
_configured_upload_dir = Path(os.getenv("UPLOAD_DIR", "uploads"))
UPLOAD_ROOT = (
    _configured_upload_dir
    if _configured_upload_dir.is_absolute()
    else BACKEND_ROOT / _configured_upload_dir
).resolve()
