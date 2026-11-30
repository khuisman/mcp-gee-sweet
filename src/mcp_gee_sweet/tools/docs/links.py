"""Which link targets may be written to a Doc, and which may be read back as links.

One rule for every entry point (#1238): the Markdown/HTML converter
(emitter._character_text_style, for text runs and image links), the editing tools'
link_url (style._text_style_and_fields: style_doc_range and
insert_softbreak_paragraph), and the read side (doc_to_ast._link_url, behind
get_doc_as_markdown). The converter writes a refused target as plain text and
reports it in dropped_links; the editing tools refuse the call
(style._link_url_error); the read side renders a stored script link as its text.
"""

from __future__ import annotations

import re

from .md_to_html import valid_gfm_domain

# dropped_links "reason" values for a target link_refusal refuses (#1180, #1189).
REASON_NO_SCHEME = "no_scheme"
REASON_UNSAFE_SCHEME = "unsafe_scheme"

# Schemes that run script or carry inline content rather than naming a resource
# (#1189). A deny-list, not an allow-list: tel:, ftps:, file: and app links such as
# vscode: are working links. Docs stores all three verbatim, and every Google export
# neutralizes them (checked live 2026-10-25), so a stored one goes nowhere in Google's
# own outputs and stays live only in ours.
SCRIPT_SCHEMES = frozenset({"javascript", "vbscript", "data"})

# RFC 3986: a scheme is case-insensitive and an open registry, so acceptance is
# structural rather than a list that drops working targets every time a new
# scheme shows up in a document.
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
# What follows a host:port target's colon (#1191): a port of up to five digits, then
# the end or a path, query or fragment. "localhost:3000/x" and "example.com:8080"
# parse as a "localhost:"/"example.com:" scheme, but name a host.
_PORT = re.compile(r"[0-9]{1,5}(?:[/?#]|$)")
# The WHATWG URL parser strips leading and trailing C0 controls and spaces, and
# removes every ASCII tab and newline anywhere, before it reads the scheme. So
# " javascript:x", "\x01javascript:x" and "java\tscript:x" all run as javascript:.
_C0_OR_SPACE = "".join(chr(c) for c in range(0x21))
_TAB_OR_NEWLINE = str.maketrans("", "", "\t\n\r")
# A scheme-less target that still names a host gets https:// (#1180). Matched
# against the whole target, which may hold no whitespace (a dead link either way).
# Protocol-relative "//host/x": the host starts with a letter or digit, so "//",
# "///x", "//?q", "//#x", "//:80" and "//-" name none. A bare "www." host follows
# GFM's extended www autolink: "www." then a valid domain with at least one more
# ".", checked by the autolinker's own md_to_html.valid_gfm_domain, so the
# relative file "WWW.md" isn't taken for a host.
_HOST_RELATIVE_LINK = re.compile(r"//[A-Za-z0-9][A-Za-z0-9.-]*(?:[:/?#]\S*)?")
_BARE_WWW_LINK = re.compile(
    r"(www\.[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+)(?:[/:?#]\S*)?", re.IGNORECASE
)


def browser_scheme(link_url: str) -> str | None:
    """The scheme a browser reads `link_url` as, lowercased, or None when it reads
    none: the target as the WHATWG URL parser sees it (_C0_OR_SPACE stripped from the
    ends, _TAB_OR_NEWLINE removed everywhere), then RFC 3986's scheme syntax."""
    url = link_url.strip(_C0_OR_SPACE).translate(_TAB_OR_NEWLINE)
    match = _SCHEME.match(url)
    return match.group()[:-1].lower() if match else None


def is_script_link(link_url: str | None) -> bool:
    """True if a browser would read `link_url` with one of SCRIPT_SCHEMES (#1189)."""
    return link_url is not None and browser_scheme(link_url) in SCRIPT_SCHEMES


def _names_a_scheme(url: str) -> bool:
    """True if stripped `url` starts with a real scheme. Not a single letter, which is
    a Windows drive ("C:/docs/x.pdf", "C:\\docs\\x"), and not a host followed by a port
    ("localhost:3000/x", "example.com:8080"; #1191). A host here is "localhost" or a
    name with a dot in it: "tel:911" and "sms:5551234" are working links with digits
    after the colon, and a reverse-DNS app scheme ("com.example.app:/cb") has no port."""
    match = _SCHEME.match(url)
    if not match:
        return False
    scheme = match.group()[:-1]
    if len(scheme) == 1:
        return False
    is_host = "." in scheme or scheme.lower() == "localhost"
    return not (is_host and _PORT.match(url, match.end()))


def link_refusal(link_url: str) -> str | None:
    """Why `link_url` can't be written to a Doc as a link (REASON_UNSAFE_SCHEME or
    REASON_NO_SCHEME), or None when storable_link_url stores it."""
    return _judge(link_url)[1]


def storable_link_url(link_url: str | None) -> str | None:
    """Return the link to hand the Docs API, or None to degrade the run to plain text.

    Docs normalises a URL that carries no scheme against its own origin, so a
    relative href ("./guide.md", "/guide.md") that this server passes through
    unchanged lands as "http://./guide.md" or "http://docs.google.com/guide.md" -
    a link that goes nowhere, reported as LK-12/EP-8 in the Markdown-fidelity
    baseline (#1120). A scheme-less target is therefore not storable: the text
    stays, the broken link is dropped. So is a drive letter or host:port that only
    looks like a scheme (_names_a_scheme, #1191).

    Any other scheme counts, not a fixed list: "HTTPS://...", "tel:", "ftps://",
    "file://" and app links such as "vscode://" are working links today, so a
    lowercase allow-list would strip the target from links that do resolve. The
    exception is SCRIPT_SCHEMES, matched as a browser reads the target
    (is_script_link), so padding or a tab inside the scheme doesn't let one through
    (#1189).

    "#..." is allowed through because same-document heading anchors are
    resolved into full URLs by the _resolve_heading_anchors pass, which runs
    after the write (#409), and a "#slug" is a working in-doc link, not a
    relative file path.

    A scheme-less target that names a host is rewritten rather than dropped
    (#1180): "//example.com/x" becomes "https://example.com/x" and
    "www.example.com" becomes "https://www.example.com". Always https, never
    http: a host that only serves plain http loses the link, by design. The www
    rule runs before the scheme match, which would read "www.example.com:8443/x"
    as a "www.example.com:" scheme.
    """
    if link_url is None:
        return None
    return _judge(link_url)[0]


def _judge(link_url: str) -> tuple[str | None, str | None]:
    """(the target to store, None) or (None, the reason it's refused)."""
    if is_script_link(link_url):
        return None, REASON_UNSAFE_SCHEME
    url = link_url.strip()
    www = _BARE_WWW_LINK.fullmatch(url)
    if www and valid_gfm_domain(www.group(1)):
        return "https://" + url, None
    if url.startswith("#") or _names_a_scheme(url):
        return url, None
    if _HOST_RELATIVE_LINK.fullmatch(url):
        return "https:" + url, None
    return None, REASON_NO_SCHEME
