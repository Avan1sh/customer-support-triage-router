"""Central config. Loaded once, imported everywhere (no more repeating this)."""
import os
from dotenv import load_dotenv

load_dotenv()

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
# Groq's limits are per model, so a second one for the chatbot adds room. Compare them
# with scripts/run_chat_eval.py before you switch.
GROQ_CHAT_MODEL = os.getenv("GROQ_CHAT_MODEL") or GROQ_MODEL

# Websites whose pages may call this API from a browser, separated by commas.
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "*").replace(" ", "").split(",")

# The header in which the hosting provider puts a visitor's address, if it has one.
CLIENT_IP_HEADER = os.getenv("CLIENT_IP_HEADER", "")

# Only send the login cookie over HTTPS. Turn on wherever the site has HTTPS.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"

STORE_NAME = os.getenv("STORE_NAME", "Acme Store")

CHATBOT_NAME = os.getenv("CHATBOT_NAME", "Stitch")

# Chatbot: the store's help text, and a URL that lists its products as JSON.
KNOWLEDGE_FILE = os.getenv("KNOWLEDGE_FILE", "data/knowledge/vampgen.md")
STORE_PRODUCTS_URL = os.getenv("STORE_PRODUCTS_URL", "")

if not os.getenv("GROQ_API_KEY"):
    raise SystemExit("GROQ_API_KEY not set. Copy .env.example to .env and add your key.")
