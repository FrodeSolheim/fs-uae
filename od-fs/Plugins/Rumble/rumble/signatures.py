from fsuae_plugin.emulation.v1 import Memory, UnreadableAddress


def matches_signature(memory: Memory, address: int, signature: bytes) -> bool:
    """Whether the memory at address holds signature: a game's code, there while it runs. False
    where the address is not RAM or ROM."""
    try:
        return memory.read(address, len(signature)) == signature
    except UnreadableAddress:
        return False
