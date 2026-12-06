"""Keep ORM links without the extra foreign keys absent from Grocy 4.5.0."""

from typing import Any

from sqlalchemy import MetaData

from grocy.db.migrations.pinned.grocy_4_5_0 import REFERENCES


def _omit_database_constraint(*_args: Any, **_kwargs: Any) -> bool:
    return False


def configure_native_references(metadata: MetaData) -> None:
    for name, references in REFERENCES.items():
        table = metadata.tables[name]
        for constraint in table.foreign_key_constraints:
            if len(constraint.elements) == 1:
                link = constraint.elements[0]
                if references.get(link.parent.name) == link.target_fullname:
                    constraint.ddl_if(callable_=_omit_database_constraint)
