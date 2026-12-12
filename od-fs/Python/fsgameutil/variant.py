"""Variant UUIDs: a variant is identified by the files it is made of."""

from collections.abc import Iterable
from uuid import NAMESPACE_URL, uuid5

# The URL the variant UUIDs have been made from since the first importers.
SHA1_URL_PREFIX = "http://sha1.fengestad.no/"


def variant_uuid(sha1s: Iterable[str]) -> str:
    """The UUID of a variant made of files with these SHA-1s (lowercase hex digits).

    Duplicates count: a WHDLoad variant with the same file twice has another UUID than one with it
    once, as the WHDLoad importer has always made them (the other importers removed duplicates).
    """
    return str(uuid5(NAMESPACE_URL, SHA1_URL_PREFIX + "/".join(sorted(sha1s))))
