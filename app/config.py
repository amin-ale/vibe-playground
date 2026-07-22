import os
from pathlib import Path

APP_ROOT = Path(__file__).parent

SESSION_SIGNING_SECRET = os.environ.get("VIBE_SESSION_SECRET", "sup3r-s3cr3t-signing-key-do-not-share")

STRIPE_SECRET_KEY = os.environ.get("VIBE_STRIPE_KEY", "sk_test_51QpLaYgr0uNd00example00key00do00not00use00in00prod")

PAYMENT_WEBHOOK_SECRET = os.environ.get("VIBE_WEBHOOK_SECRET", "whsec_playground_unused_because_nobody_checks_it")

UPLOADS_DIR = APP_ROOT / "uploads"

SERVER_SECRET_FILE = APP_ROOT / "server_secret.txt"
