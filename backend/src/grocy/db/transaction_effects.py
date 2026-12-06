"""Work outside the database, such as file deletes, that follows a transaction's outcome.

A file write or delete cannot roll back with the database. Code that changes rows and
files together registers the file step here, so the file follows the committed rows.
"""

import logging
from collections.abc import Callable
from typing import Any, Protocol

from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction

_ON_COMMIT = "grocy_on_commit"
_ON_ROLLBACK = "grocy_on_rollback"

Effect = Callable[[], object]


class _HasInfo(Protocol):
    @property
    def info(self) -> dict[Any, Any]: ...


def on_commit(session: _HasInfo, effect: Effect) -> None:
    """Run `effect` after the current transaction commits; drop it otherwise."""
    session.info.setdefault(_ON_COMMIT, []).append(effect)


def on_rollback(session: _HasInfo, effect: Effect) -> None:
    """Run `effect` when the current transaction ends without a commit."""
    session.info.setdefault(_ON_ROLLBACK, []).append(effect)


def _run(effects: list[Effect]) -> None:
    for effect in effects:
        try:
            effect()
        except OSError:
            # The transaction outcome is final; a failed file step must not report it as failed.
            logging.getLogger(__name__).exception("Could not apply a transaction file effect")


@event.listens_for(Session, "after_commit")
def _committed(session: Session) -> None:
    if session.in_nested_transaction():
        return
    session.info.pop(_ON_ROLLBACK, None)
    _run(session.info.pop(_ON_COMMIT, []))


@event.listens_for(Session, "after_transaction_end")
def _ended(session: Session, transaction: SessionTransaction) -> None:
    if transaction.parent is not None:
        return
    session.info.pop(_ON_COMMIT, None)
    _run(session.info.pop(_ON_ROLLBACK, []))
