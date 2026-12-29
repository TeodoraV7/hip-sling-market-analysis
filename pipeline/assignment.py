"""Experiment assignment, a port of nomad-web src/lib/fnv1a.ts and src/lib/experiment.ts."""

from pipeline.config import EXPERIMENTS


def fnv1a32(text: str) -> int:
    """FNV-1a, 32 bits, over the UTF-8 bytes."""
    value = 0x811C9DC5
    for byte in text.encode():
        value = ((value ^ byte) * 0x01000193) & 0xFFFFFFFF
    return value


def variant_for(experiment_id: str, visitor_id: str) -> str | None:
    """The variant the website gives this visitor; None for an unknown experiment."""
    variants = EXPERIMENTS.get(experiment_id)
    if variants is None:
        return None
    return variants[0 if fnv1a32(f"{experiment_id}:{visitor_id}") % 10000 < 5000 else 1]
