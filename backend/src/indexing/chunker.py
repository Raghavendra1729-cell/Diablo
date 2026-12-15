import re
from dataclasses import dataclass

from src.config import settings

_SEPARATORS = ["\n# ", "\n## ", "\n### ", "\n\n", "\n", " ", ""]


@dataclass
class Chunk:
    index: int
    text: str
    start_line: int
    end_line: int
    heading: str = ""


def _pieces(text: str, start: int, end: int, separators: list[str], size: int) -> list[tuple[int, int]]:
    """Cuts text[start:end] into spans of at most size characters. A separator stays at the
    front of the span that follows it, so the spans always join back into the original text."""
    if end - start <= size:
        return [(start, end)]
    for i, sep in enumerate(separators):
        if sep == "" or text.find(sep, start, end) != -1:
            break
    if sep == "":
        return [(j, j + 1) for j in range(start, end)]
    cuts = []
    at = text.find(sep, start + 1, end)
    while at != -1:
        cuts.append(at)
        at = text.find(sep, at + 1, end)
    bounds = [start, *cuts, end]
    spans = []
    for a, b in zip(bounds, bounds[1:]):
        spans.extend(_pieces(text, a, b, separators[i + 1 :], size))
    return spans


def _spans(text: str) -> list[tuple[int, int]]:
    """Joins neighbouring pieces up to chunk_size. The next chunk starts with the last
    pieces of the previous one, as many as fit inside chunk_overlap."""
    size, overlap = settings.chunk_size, settings.chunk_overlap
    spans = []
    window: list[tuple[int, int]] = []
    total = 0
    for piece in _pieces(text, 0, len(text), _SEPARATORS, size):
        length = piece[1] - piece[0]
        if window and total + length > size:
            spans.append((window[0][0], window[-1][1]))
            while window and (total > overlap or total + length > size):
                total -= window[0][1] - window[0][0]
                window.pop(0)
        window.append(piece)
        total += length
    if window:
        spans.append((window[0][0], window[-1][1]))
    return spans


_HEADING = re.compile(r"^(#{1,6})[ \t]+(.*)$")


def _title(rest: str) -> str:
    """A heading's text without a closing run of hashes ("## Title ##"), which needs a space before it."""
    text = rest.strip()
    bare = text.rstrip("#")
    return bare.rstrip() if bare == "" or bare[-1] in " \t" else text


def _headings(text: str) -> list[tuple[int, int, str]]:
    """(offset, level, title) of every markdown heading outside code fences."""
    found, offset, fenced = [], 0, False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced and (m := _HEADING.match(line.rstrip("\r\n"))) and (title := _title(m.group(2))):
            found.append((offset, len(m.group(1)), title))
        offset += len(line)
    return found


def _heading_at(headings: list[tuple[int, int, str]], start: int) -> str:
    """The headings a chunk starting at start sits under, so a chunk cut from the middle of a section
    still says what it is about."""
    path: list[tuple[int, str]] = []
    for offset, level, title in headings:
        if offset >= start:
            break
        path = [p for p in path if p[0] < level] + [(level, title)]
    return " > ".join(title for _, title in path)


def chunk_prose(text: str) -> list[Chunk]:
    chunks = []
    headings = _headings(text)
    for start, end in _spans(text):
        piece = text[start:end]
        body = piece.strip()
        if not body:
            continue
        start += len(piece) - len(piece.lstrip())
        end = start + len(body)
        start_line = text.count("\n", 0, start) + 1
        end_line = text.count("\n", 0, end - 1) + 1
        chunks.append(Chunk(len(chunks), body, start_line, end_line, _heading_at(headings, start)))
    return chunks
