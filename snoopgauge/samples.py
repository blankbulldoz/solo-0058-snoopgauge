from pathlib import Path

from .codec import decode

EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'
AVAILABLE = {'bench', 'boundary', 'incident', 'querywait'}


def sample(key):
    return decode((EXAMPLES / f'{key}.json').read_bytes())
