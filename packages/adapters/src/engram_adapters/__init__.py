"""Source adapters: one module per source, each turning that source into Items."""

from engram_adapters.base import Adapter

# The adapters `engram sync` runs, in order. Register each new source here.
ADAPTERS: tuple[Adapter, ...] = ()
