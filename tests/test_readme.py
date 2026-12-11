"""README.md becomes the PyPI project page, and PyPI silently strips any image
whose src isn't an absolute URL: v0.9.0 shipped with no logo that way (#706, #708).
"""

import re
from pathlib import Path

import pytest

_README = Path(__file__).resolve().parent.parent / "README.md"

_FENCE = re.compile(r"^(```|~~~).*?^\1", re.MULTILINE | re.DOTALL)
_IMAGE_SOURCES = (
    re.compile(r"!\[[^\]]*\]\(\s*<?([^\s)>]+)"),  # ![alt](src)
    re.compile(r"<img\b[^>]*?\ssrc\s*=\s*[\"']?([^\"'\s>]+)", re.IGNORECASE),
)
# ![alt][label], ![label][] or ![label]
_REFERENCE_IMAGE = re.compile(r"!\[([^\]]*)\](\[[^\]]*\])?(?!\()")
_DEFINITION = re.compile(r"^ {0,3}\[([^\]]+)\]:\s*<?([^\s>]+)", re.MULTILINE)


def _image_sources(text: str) -> list[str]:
    text = _FENCE.sub("", text)
    sources = [src for pattern in _IMAGE_SOURCES for src in pattern.findall(text)]
    definitions = {label.lower(): url for label, url in _DEFINITION.findall(text)}
    for alt, label in _REFERENCE_IMAGE.findall(text):
        # One naming no definition is plain text, not an image.
        if url := definitions.get((label.strip("[]") or alt).lower()):
            sources.append(url)
    return sources


def _not_absolute(text: str) -> list[str]:
    return [src for src in _image_sources(text) if not src.lower().startswith("https://")]


def test_every_readme_image_is_an_absolute_https_url():
    text = _README.read_text(encoding="utf-8")
    # The logo and the demo screenshot: an empty list would mean the patterns broke.
    assert len(_image_sources(text)) >= 2
    assert _not_absolute(text) == []


@pytest.mark.parametrize(
    "bad",
    [
        '<img src="docs/assets/logo.png">',
        "<img\n  alt=\"x\"\n  src='docs/assets/logo.png'>",
        "![logo](docs/assets/logo.png)",
        "[![logo](docs/assets/logo.png)](https://example.com)",
        "![logo](http://example.com/logo.png)",
        "![logo](//example.com/logo.png)",
        "![logo][img]\n\n[img]: docs/assets/logo.png",
        "![logo][]\n\n[logo]: docs/assets/logo.png",
        "![Logo]\n\n[logo]: docs/assets/logo.png",
        "[![logo]](https://example.com)\n\n[logo]: docs/assets/logo.png",
    ],
)
def test_catches_an_image_pypi_would_strip(bad):
    assert len(_not_absolute(bad)) == 1


@pytest.mark.parametrize(
    "good",
    [
        '<img src="https://example.com/logo.png">',
        "![logo](https://example.com/logo.png)",
        "![logo][img]\n\n[img]: https://example.com/logo.png",
        "![logo]\n\n[logo]: https://example.com/logo.png",
        "![not an image]",
        "```markdown\n![logo](docs/assets/logo.png)\n```",
    ],
)
def test_accepts_an_image_pypi_keeps(good):
    assert _not_absolute(good) == []
