"""What the chatbot knows: the store's help text and its live product list.

Both are small enough to put in the prompt whole. That is simpler than retrieval,
and the bot can't miss a policy because a search didn't find it.
"""
import time
from functools import lru_cache
from pathlib import Path

import httpx

from app.config import KNOWLEDGE_FILE, STORE_PRODUCTS_URL
from app.observability.logger import get_logger

_log = get_logger()

_PROJECT_ROOT = Path(__file__).parent.parent  # a relative path starts here

_FRESH_S = 10 * 60
_RETRY_S = 60  # after a failure, so a store that is down doesn't slow every chat
_MAX_PRODUCTS = 100  # keeps the prompt bounded; beyond this, use retrieval

_products = ""
_next_fetch = 0.0


@lru_cache
def help_text() -> str:
    return (_PROJECT_ROOT / KNOWLEDGE_FILE).read_text(encoding="utf-8")


def _describe(product: dict) -> str:
    was = f" (was ${product['originalPrice']:.2f})" if product.get("originalPrice") else ""
    colors = ", ".join(color["name"] for color in product["colors"])
    return (
        f"- {product['name']} ({product['category']}): ${product['price']:.2f}{was}. "
        f"Sizes: {', '.join(product['sizes'])}. Colours: {colors}. "
        f"{product['description']} {'; '.join(product['details'])}"
    )


def product_list() -> str:
    """The store's products, one per line. Empty if they can't be loaded.

    If a refresh fails, the last good list is kept.
    """
    global _products, _next_fetch
    if not STORE_PRODUCTS_URL or time.monotonic() < _next_fetch:
        return _products
    _next_fetch = time.monotonic() + _RETRY_S
    try:
        response = httpx.get(STORE_PRODUCTS_URL, timeout=5)
        response.raise_for_status()
        _products = "\n".join(_describe(p) for p in response.json()[:_MAX_PRODUCTS])
        _next_fetch = time.monotonic() + _FRESH_S
    except Exception:
        _log.error("products_unavailable", exc_info=True)
    return _products
