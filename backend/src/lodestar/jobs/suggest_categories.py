"""Suggest a category for every imported bank line still waiting for one (issue #137, design §6.1).

Runs in the background right after an upload, and every few minutes to catch up (after a restart,
or once the model is back). One model at a time (design §6): the examples of every waiting line
are fetched first with the embedder, then the chat model is asked about each line in turn, so
drafts fill in one by one in the Inbox. A model that does not answer stops the run: the lines stay
queued with a note, and the next run tries again.
"""

import logging
import threading
from collections.abc import Callable, Sequence

from langchain_core.language_models import BaseChatModel

from lodestar.adapters.db.drafts_repo import DraftRepository, StoredDraft
from lodestar.adapters.db.examples_index import Example
from lodestar.ai.graphs.parse_message import EXAMPLES, ParseContext
from lodestar.ai.graphs.suggest_category import BankMovement, suggest_category
from lodestar.ai.retrieval import bank_search_text
from lodestar.domain.review_notes import encode, note

log = logging.getLogger(__name__)

# The language model did not answer: the category comes when it is back, or the user picks it.
MODEL_DOWN = encode([note("model_down")]) or ""

Retriever = Callable[[str], Sequence[Example]]


def movement(stored: StoredDraft) -> BankMovement:
    """The draft's line, with what the bank said about it."""
    [line] = stored.lines[:1]
    details = stored.draft.origin_text if stored.draft.origin_text != line.note else None
    return BankMovement(line=line, details=details, hint=stored.draft.bank_category)


class CategorySuggester:
    def __init__(
        self,
        drafts: DraftRepository,
        model: BaseChatModel,
        context: Callable[[], ParseContext],
        retriever: Retriever | None = None,
    ) -> None:
        self._drafts = drafts
        self._model = model
        self._context = context
        self.retriever = retriever
        self._lock = threading.Lock()
        self._again = False  # a run was asked for while one was going

    def _examples(self, stored: StoredDraft) -> list[Example]:
        if self.retriever is None:
            return []
        query = bank_search_text(stored.lines[0].note or "", stored.draft.origin_text)
        try:
            return list(self.retriever(query))[:EXAMPLES]
        except Exception:  # the suggestion still works without examples
            log.warning("example retrieval failed; suggesting without examples", exc_info=True)
            return []

    def run(self) -> int:
        """Suggest every queued draft; returns how many were handled. One run at a time: a
        second call while one runs only asks it to look for new drafts before it ends."""
        if not self._lock.acquire(blocking=False):
            self._again = True
            return 0
        try:
            handled = 0
            while True:
                self._again = False
                queued = [d for d in self._drafts.queued() if d.lines]
                if not queued:
                    if self._again:
                        continue
                    return handled
                ctx = self._context()
                examples = [self._examples(stored) for stored in queued]  # embedder first
                for index, (stored, found) in enumerate(zip(queued, examples, strict=True)):
                    assert stored.draft.id is not None
                    try:
                        result = suggest_category(self._model, ctx, movement(stored), found)
                    except Exception:
                        log.warning("the model did not answer; lines stay queued", exc_info=True)
                        waiting = [d.draft.id for d in queued[index:] if d.draft.id is not None]
                        self._drafts.wait_for_model(waiting, MODEL_DOWN)
                        return handled
                    self._drafts.apply_suggestion(
                        stored.draft.id,
                        stored.draft.version,
                        result.category,
                        result.subcategory,
                        result.review_note,
                    )
                    handled += 1
        finally:
            self._lock.release()
