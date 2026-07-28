import bleach

ALLOWED_TAGS = [
    "p", "br", "b", "i", "u", "s", "strong", "em", "h1", "h2", "h3",
    "ul", "ol", "li", "blockquote", "a", "table", "thead", "tbody",
    "tr", "td", "th", "span",
]
ALLOWED_ATTRS = {"a": ["href"], "span": ["style"]}

def clean_html(raw_html: str) -> str:
    return bleach.clean(raw_html, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS, strip=True)
