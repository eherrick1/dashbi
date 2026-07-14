"""Common interface every source adapter implements, so HE / STR / guest
scores plug into the same pipeline as ProfitSword."""
from abc import ABC, abstractmethod

class Source(ABC):
    name = "base"

    @abstractmethod
    def pull(self, **kwargs):
        """Fetch raw records from the source API. Returns a list of dicts."""

    @abstractmethod
    def normalize(self, records, **kwargs):
        """Return normalized fact-row dicts ready for storage upsert."""
