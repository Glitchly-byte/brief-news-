"""Spot stories that look like an attack instead of news. A hit drops that one story."""
import re
from .ai_trap import ai_trap
from .clean import mixed_letters

SIGNS = [
    ("script", re.compile(r"(?i)<\s*/?\s*(script|iframe|object|embed|svg|img|link|meta)\b|javascript\s*:|vbscript\s*:|data\s*:\s*text/html|\bon(error|load|click|mouseover)\s*=")),
    ("command", re.compile(r"(?i)powershell(\.exe)?\s+-|\b(curl|wget)\s+\S*https?:|\|\s*(ba)?sh\b|\brm\s+-rf\s+/|cmd(\.exe)?\s+/c\b|\bbase64\s+-d\b")),
    ("code", re.compile(r"(?i)\beval\s*\(|\bdocument\.(cookie|write|location)|\bwindow\.location|\bintent://|\bfunction\s*\(\s*\)\s*\{|\$\{jndi:|\{\{.{0,60}\}\}")),
    ("encoded blob", re.compile(r"[A-Za-z0-9+/=_-]{90,}|(?:%[0-9a-fA-F]{2}){8,}|(?:\\x[0-9a-fA-F]{2}){6,}")),
]


def suspicious(text):
    """A short reason, or None. Give it text with the page's normal markup removed, before final cleaning."""
    for reason, pattern in SIGNS:
        if pattern.search(text):
            return reason
    # Tricks a real newsroom never uses: flipped direction, percent codes, words spelled out letter by letter.
    if re.search(r"[\u202d\u202e]", text):
        return "backwards text"
    if len(re.findall(r"%[0-9a-fA-F]{2}", text)) >= 3:
        return "coded text"
    parts = text.split()
    if len(parts) >= 12 and sum(len(p) == 1 and p.isalnum() for p in parts) > 0.5 * len(parts):
        return "spelled-out letters"
    if ai_trap(text):
        return "instructions to an AI"
    if mixed_letters(text):
        return "lookalike letters"
    hidden = len(re.findall(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\U000e0000-\U000e007f]", text))
    if hidden > 8:
        return "hidden characters"
    return None
