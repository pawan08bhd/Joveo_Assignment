"""Long-term memory (stretch goal).

A LangGraph Store remembers user preferences such as preferred currency across
separate runs. This is deliberately tiny: an InMemoryStore by default, keyed by
user id. In production you would swap in a persistent store; the interface is
the same, which is the point of using the Store abstraction.
"""

from __future__ import annotations

from typing import Optional

from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

# Namespace for everything we remember about a user's preferences.
_NAMESPACE = ("preferences",)


def build_store() -> BaseStore:
    """The default store. Swap for a persistent backend without touching nodes."""
    return InMemoryStore()


def load_preferences(store: Optional[BaseStore], user_id: str) -> dict:
    """Return saved preferences for a user, or an empty dict."""
    if store is None or not user_id:
        return {}
    item = store.get(_NAMESPACE, user_id)
    return dict(item.value) if item else {}


def save_preferences(store: Optional[BaseStore], user_id: str, prefs: dict) -> None:
    """Merge new preferences into whatever is already saved for the user."""
    if store is None or not user_id or not prefs:
        return
    current = load_preferences(store, user_id)
    current.update({k: v for k, v in prefs.items() if v is not None})
    store.put(_NAMESPACE, user_id, current)
