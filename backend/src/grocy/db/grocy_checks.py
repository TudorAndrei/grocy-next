from sqlalchemy import CheckConstraint

from grocy.db.migrations.pinned.grocy_4_5_0 import CHECKS


def native_checks(table: str) -> tuple[CheckConstraint, ...]:
    return tuple(CheckConstraint(expression) for expression in CHECKS[table])
