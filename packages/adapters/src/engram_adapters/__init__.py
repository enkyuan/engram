"""Source adapters: one module per source, each turning that source into Items."""

from engram_adapters.base import Adapter
from engram_adapters.craft import Craft
from engram_adapters.gdocs import GoogleDocs
from engram_adapters.pond import Pond
from engram_adapters.safari import SafariCloudTabs, SafariReadingList, SafariTabs

# The adapters `engram sync` runs, in order. Register each new source here.
ADAPTERS: tuple[Adapter, ...] = (
    Pond(),
    SafariTabs(),
    SafariReadingList(),
    SafariCloudTabs(),
    Craft(),
    GoogleDocs(),
)
