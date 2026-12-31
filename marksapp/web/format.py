"""How messages and statuses look on the page: WhatsApp-style bubbles, status labels,
coloured chips and the "Open in WhatsApp" button. Everything that comes from files is escaped."""
from __future__ import annotations

import html
import re

_LABELS = {
    "ready": "🟢 Ready", "review": "🟡 Needs review", "blocked": "🔴 Blocked", "approved": "✅ Approved",
    "sent": "📤 Sent", "accepted": "📤 Sent", "failed": "⚠️ Failed", "unknown": "⚠️ Unknown — check",
    "skipped": "⏭ Skipped", "sending": "⏳ Sending",
}
_TARGETS = {"app": "_self", "desktop": "_self"}
_BOLD = re.compile(r"\*([^*\n]+)\*")


def bubble(body: str) -> str:
    """The message as WhatsApp shows it: *bold* in bold, line breaks kept, everything escaped."""
    lines = [_BOLD.sub(r"<b>\1</b>", html.escape(line, quote=False)) for line in body.split("\n")]
    return f'<div class="wa-bubble">{"<br>".join(lines)}</div>'


def chat(body: str) -> str:
    return f'<div class="wa-chat">{bubble(body)}</div>'


def status_label(status: str) -> str:
    return _LABELS.get(status, status)


def chip(text: str, colour: str = "grey") -> str:
    return f'<span class="chip chip-{colour}">{html.escape(text)}</span>'


def whatsapp_link(url: str, kind: str, label: str = "Open in WhatsApp") -> str:
    """A button-looking link. The desktop app opens without leaving the page. WhatsApp Web and
    wa.me links open in a new tab: WhatsApp Web's pages isolate themselves, so a tab can't be reused."""
    target = _TARGETS.get(kind, "_blank")
    return (f'<a class="wa-btn" href="{html.escape(url, quote=True)}" target="{target}" '
            f'rel="noopener">{html.escape(label)}</a>')


whatsapp_link_html = whatsapp_link  # older name
