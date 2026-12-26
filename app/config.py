"""Central config. Loaded once, imported everywhere (no more repeating this)."""
import os
from dotenv import load_dotenv

load_dotenv()

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# Only send the login cookie over HTTPS. Turn on wherever the site has HTTPS.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"

if not os.getenv("GROQ_API_KEY"):
    raise SystemExit("GROQ_API_KEY not set. Copy .env.example to .env and add your key.")
