"""Crash reports' envelopes, with no SDK, network or UI: reading and writing Sentry's envelope
format, replacing the home directory with ~ in what they hold, the event as readable JSON, and
adding the log and the memory dump as attachments when a report is sent.

An envelope is a JSON header line, then per item a JSON header line and the item's payload: as many
bytes as the header's length says, or up to the end of the line when it has no length."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fsuae.files import write_file_atomically

# A Windows path: a drive letter or a UNC path's start.
WINDOWS_PATH_PATTERN = re.compile(r"^(?:[A-Za-z]:|\\\\)")


# The attachments added when a report is sent. Sentry processes an event.minidump attachment
# together with the event in the same envelope.
LOG_ATTACHMENT_HEADERS = {
    "type": "attachment",
    "filename": "FS-UAE-5.log.txt",
    "content_type": "text/plain",
}
MEMORY_DUMP_ATTACHMENT_HEADERS = {
    "type": "attachment",
    "filename": "minidump.dmp",
    "attachment_type": "event.minidump",
}


class EnvelopeError(ValueError):
    """The data is not an envelope."""


@dataclass(frozen=True)
class Item:
    """An item: its headers (without the length, which is the payload's) and its payload."""

    headers: dict[str, Any]
    payload: bytes

    @property
    def type(self) -> str | None:
        value = self.headers.get("type")
        return value if isinstance(value, str) else None


@dataclass(frozen=True)
class Envelope:
    headers: dict[str, Any]
    items: tuple[Item, ...]

    def event(self) -> dict[str, Any] | None:
        """The event, from the first event item, or None if there is none; raises EnvelopeError if
        it is not a JSON object."""
        for item in self.items:
            if item.type == "event":
                try:
                    event = json.loads(item.payload)
                except ValueError as e:
                    raise EnvelopeError(f"Invalid event: {e}") from e
                if not isinstance(event, dict):
                    raise EnvelopeError("The event is not a JSON object")
                return event
        return None


def parse_envelope(data: bytes) -> Envelope:
    """Reads an envelope from its bytes; raises EnvelopeError if they are not one."""
    headers, pos = _read_headers(data, 0)
    items: list[Item] = []
    while pos < len(data):
        item_headers, pos = _read_headers(data, pos)
        length = item_headers.pop("length", None)
        if length is None:
            end = data.find(b"\n", pos)
            end = len(data) if end < 0 else end
        elif isinstance(length, int) and not isinstance(length, bool) and length >= 0:
            end = pos + length
            if end > len(data):
                raise EnvelopeError("An item is shorter than its length")
        else:
            raise EnvelopeError(f"An item has an invalid length: {length!r}")
        items.append(Item(item_headers, data[pos:end]))
        pos = end
        if pos < len(data):
            if data[pos : pos + 1] != b"\n":
                raise EnvelopeError("An item's payload is not followed by a new line")
            pos += 1
    return Envelope(headers, tuple(items))


def with_attachments(
    envelope: Envelope, log: bytes | None = None, memory_dump: bytes | None = None
) -> Envelope:
    """The envelope to send: with the log copy and the minidump as attachments after its items,
    each only when given."""
    items = list(envelope.items)
    if log is not None:
        items.append(Item(dict(LOG_ATTACHMENT_HEADERS), log))
    if memory_dump is not None:
        items.append(Item(dict(MEMORY_DUMP_ATTACHMENT_HEADERS), memory_dump))
    return Envelope(envelope.headers, tuple(items))


def serialize_envelope(envelope: Envelope) -> bytes:
    """The envelope's bytes, every item with its length."""
    lines = [_json_bytes(envelope.headers)]
    for item in envelope.items:
        lines.append(_json_bytes({**item.headers, "length": len(item.payload)}))
        lines.append(item.payload)
    return b"\n".join(lines)


def read_envelope(path: str) -> Envelope:
    """Reads the envelope in the file at path; raises OSError or EnvelopeError."""
    with open(path, "rb") as f:
        return parse_envelope(f.read())


def write_envelope(envelope: Envelope, path: str) -> None:
    """Writes the envelope to the file at path, replacing it only once it is written."""
    write_file_atomically(path, serialize_envelope(envelope))


def write_event_json(envelope: Envelope, path: str) -> None:
    """Writes the envelope's event as indented JSON to the file at path, for reading; raises
    EnvelopeError if the envelope has no event."""
    event = envelope.event()
    if event is None:
        raise EnvelopeError("The envelope has no event")
    write_file_atomically(path, _json_bytes(event, indent=2) + b"\n")


def clean_envelope(envelope: Envelope, home: str) -> Envelope:
    """The envelope with the home directory replaced by ~ (as clean_text does) in all its text: its
    header, its items' headers (an attachment's file name), its items' JSON and its text
    attachments. Other attachments' payloads (a minidump) are left as they are."""
    replace = _home_replacer(home)
    return Envelope(
        _clean_headers(envelope.headers, replace),
        tuple(_clean_item(item, replace) for item in envelope.items),
    )


def clean_text(text: str, home: str) -> str:
    """The text with the home directory replaced by ~ where it is a whole path or the start of
    one, not where it starts a longer name (/home/ab in /home/abc). A Windows home directory
    (C:\\Users\\ab) is found with either kind of slash and in any case."""
    return _home_replacer(home)(text)


type _Replacer = Callable[[str], str]


def _home_replacer(home: str) -> _Replacer:
    if WINDOWS_PATH_PATTERN.match(home):
        separator, flags, min_parts = r"[\\/]+", re.IGNORECASE, 2
    else:
        separator, flags, min_parts = "/", re.NOFLAG, 1
    parts = re.split(separator, home.rstrip("\\/"))
    if sum(1 for part in parts if part) < min_parts:
        return lambda text: text
    body = separator.join(re.escape(part) for part in parts)
    pattern = re.compile(r"(?<!\w)" + body + r"(?!\w|[.\-]\w)", flags)
    return lambda text: pattern.sub("~", text)


def _clean_item(item: Item, replace: _Replacer) -> Item:
    headers = _clean_headers(item.headers, replace)
    payload = _clean_payload(item, replace)
    if headers == item.headers and payload == item.payload:
        return item
    return Item(headers, payload)


def _clean_payload(item: Item, replace: _Replacer) -> bytes:
    kind = _attachment_kind(item) if item.type == "attachment" else "json"
    if kind == "json":
        try:
            value = json.loads(item.payload)
        except ValueError:
            return item.payload
        cleaned = _clean_json(value, replace)
        return item.payload if cleaned == value else _json_bytes(cleaned)
    if kind == "text":
        text = item.payload.decode("UTF-8", errors="surrogateescape")
        return replace(text).encode("UTF-8", errors="surrogateescape")
    return item.payload


def _clean_headers(headers: dict[str, Any], replace: _Replacer) -> dict[str, Any]:
    return {replace(k): _clean_json(v, replace) for k, v in headers.items()}


def _attachment_kind(item: Item) -> str:
    """How an attachment is cleaned, from its content type or else its file name: "json", "text"
    or "binary" (left as it is)."""
    content_type = item.headers.get("content_type")
    filename = item.headers.get("filename")
    if isinstance(content_type, str):
        if content_type == "application/json":
            return "json"
        return "text" if content_type.startswith("text/") else "binary"
    if isinstance(filename, str):
        if filename.endswith(".json"):
            return "json"
        if filename.endswith((".txt", ".log")):
            return "text"
    return "binary"


def _clean_json(value: Any, replace: _Replacer) -> Any:
    if isinstance(value, str):
        return replace(value)
    if isinstance(value, list):
        return [_clean_json(v, replace) for v in value]
    if isinstance(value, dict):
        return {replace(k): _clean_json(v, replace) for k, v in value.items()}
    return value


def _json_bytes(value: Any, indent: int | None = None) -> bytes:
    """The value as JSON in UTF-8, compact unless indented, escaping only what UTF-8 cannot hold
    (lone surrogates)."""
    separators = None if indent else (",", ":")
    try:
        text = json.dumps(value, ensure_ascii=False, indent=indent, separators=separators)
        return text.encode("UTF-8")
    except UnicodeEncodeError:
        return json.dumps(value, indent=indent, separators=separators).encode("UTF-8")


def _read_headers(data: bytes, pos: int) -> tuple[dict[str, Any], int]:
    """The JSON object on the line at pos, and the position after the line."""
    end = data.find(b"\n", pos)
    end = len(data) if end < 0 else end
    try:
        headers = json.loads(data[pos:end])
    except ValueError as e:
        raise EnvelopeError(f"Invalid headers: {e}") from e
    if not isinstance(headers, dict):
        raise EnvelopeError("The headers are not a JSON object")
    return headers, end + 1
