"""Frozen inputs of the migration revisions.

An applied revision must give the same result after later application changes.
Revisions import only this package, never live application modules. The runtime
can read these pinned definitions, but this package must not import the runtime.
"""
