"""Extension signals decoupling request lifecycle transitions from matching & notifications."""

from django.dispatch import Signal

# Dispatched via transaction.on_commit with kwargs: request_id (UUID), reason (str).
request_activated = Signal()

# Dispatched via transaction.on_commit with kwargs: request_id (UUID), status (str).
request_closed = Signal()
