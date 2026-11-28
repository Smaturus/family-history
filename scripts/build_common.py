"""Shared primitives for the site generator: HTML escaping and path constants."""
import html
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data" / "family.yaml"
CONTENT_PATH = ROOT / "content" / "content.yaml"
OUTPUT_PATH = ROOT / "index.html"
CSS = ROOT / "assets" / "site.css"
SEARCH_JS = ROOT / "assets" / "search.js"


def esc(text: str) -> str:
    return html.escape((text or "").rstrip(), quote=True)
