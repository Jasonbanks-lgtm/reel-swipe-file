import os
from pathlib import Path

# In Produktion zeigt DATA_DIR auf ein persistentes Volume (z.B. Railway Volume
# unter /data). Lokal fällt es auf das Projektverzeichnis zurück.
DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).parent))

DOWNLOAD_DIR = DATA_DIR / "downloads"
THUMBNAILS_DIR = DATA_DIR / "shots"
GENERATED_SCRIPTS_DIR = DATA_DIR / "generated_scripts"
CUSTOMER_UPLOADS_DIR = DATA_DIR / "customer_uploads"
