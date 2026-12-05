"""Render article text: blank-line paragraphs, ## / ### headings, - lists and **bold**. Everything is escaped first."""
import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()
BOLD = re.compile(r"\*\*(.+?)\*\*")


def _inline(text):
    return BOLD.sub(r"<strong>\1</strong>", escape(text.strip()))


def render_article(text):
    html = []
    for block in re.split(r"\n\s*\n", (text or "").replace("\r\n", "\n").strip()):
        lines = [line for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        first = lines[0].strip()
        if first.startswith("### "):
            html.append(f"<h3>{_inline(first[4:])}</h3>")
            lines = lines[1:]
        elif first.startswith("## ") or first.startswith("# "):
            html.append(f"<h2>{_inline(first.split(' ', 1)[1])}</h2>")
            lines = lines[1:]
        if not lines:
            continue
        if all(line.strip()[:2] in ("- ", "* ", "• ") for line in lines):
            items = "".join(f"<li>{_inline(line.strip()[2:])}</li>" for line in lines)
            html.append(f"<ul>{items}</ul>")
        else:
            html.append("<p>" + "<br>".join(_inline(line) for line in lines) + "</p>")
    return mark_safe("\n".join(html))


register.filter("article_body", render_article)
