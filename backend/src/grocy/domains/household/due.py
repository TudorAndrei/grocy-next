"""Due state of chores, batteries and tasks as Grocy's overview pages compute it."""

from datetime import datetime, timedelta

_END_OF_DAY = "%Y-%m-%d 23:59:59"
_TIMESTAMP = "%Y-%m-%d %H:%M:%S"


def due_type(due: str, now: datetime, soon_days: float, *, date_only: bool = False) -> str:
    """ "overdue", "duetoday", "duesoon" or "" by text comparison of SQL timestamps.

    Date-only items (tasks) become overdue after the end of yesterday and due soon
    until the end of the last day; timed items compare with the current time.
    """
    if date_only:
        overdue_before = (now - timedelta(days=1)).strftime(_END_OF_DAY)
    else:
        overdue_before = now.strftime(_TIMESTAMP)
    if due < overdue_before:
        return "overdue"
    if due <= now.strftime(_END_OF_DAY):
        return "duetoday"
    if soon_days > 0:
        try:
            threshold = (now + timedelta(days=soon_days)).strftime(
                _END_OF_DAY if date_only else _TIMESTAMP
            )
        except OverflowError:
            threshold = "9999-12-31 23:59:59"
        if due <= threshold:
            return "duesoon"
    return ""
