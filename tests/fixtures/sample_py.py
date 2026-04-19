from typing import Optional


class DataProcessor:
    """Process data records."""

    def __init__(self, source: str, batch_size: int = 100):
        self.source = source
        self.batch_size = batch_size

    def process(self, data: list[dict], filter_fn: Optional[callable] = None) -> list[dict]:
        """Process a batch of data records."""
        if filter_fn:
            data = [d for d in data if filter_fn(d)]
        return data[:self.batch_size]


def transform(value: str, uppercase: bool = False) -> str:
    """Transform a string value."""
    return value.upper() if uppercase else value.lower()
