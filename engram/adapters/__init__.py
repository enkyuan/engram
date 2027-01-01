"""Source adapters: one module per source, each turning that source into Items."""

from engram.adapters.base import Adapter
from engram.adapters.craft import Craft
from engram.adapters.gdocs import GoogleDocs
from engram.adapters.pond import Pond
from engram.adapters.safari import SafariCloudTabs, SafariReadingList, SafariTabs

# The adapters `engram sync` runs, in order. Register each new source here.
ADAPTERS: tuple[Adapter, ...] = (
    Pond(),
    SafariTabs(),
    SafariReadingList(),
    SafariCloudTabs(),
    Craft(),
    GoogleDocs(),
)
