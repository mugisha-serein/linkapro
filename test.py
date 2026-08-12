import django.db.backends.postgresql.base

django.db.backends.postgresql.base.DatabaseWrapper._get_connection_params = (
    lambda self: {}
)
