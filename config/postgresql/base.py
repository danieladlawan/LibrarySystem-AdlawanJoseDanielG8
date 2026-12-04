"""PostgreSQL backend that can drop Django's temporary test database.

Supabase's pooler keeps a session on ``test_postgres`` after the test client
disconnects. Closing that session first lets ``manage.py test`` finish.
"""

import time

from django.db.backends.postgresql.base import DatabaseWrapper as PostgresDatabaseWrapper
from django.db.backends.postgresql.creation import DatabaseCreation
from django.db.utils import OperationalError


class Creation(DatabaseCreation):
    def _destroy_test_db(self, test_database_name, verbosity):
        last_error = None
        for attempt in range(6):
            try:
                with self._nodb_cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = %s AND pid <> pg_backend_pid()",
                        [test_database_name],
                    )
                super()._destroy_test_db(test_database_name, verbosity)
                return
            except OperationalError as exc:
                last_error = exc
                time.sleep(1)
        raise last_error


class DatabaseWrapper(PostgresDatabaseWrapper):
    creation_class = Creation
