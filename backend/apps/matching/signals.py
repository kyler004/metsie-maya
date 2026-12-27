"""Extension signals decoupling wave alert creation and cancellations from notifications."""

from django.dispatch import Signal

# Dispatched via transaction.on_commit with kwargs:
# request_id (UUID), wave_id (UUID), alert_ids (list[UUID]).
wave_alerts_created = Signal()

# Dispatched via transaction.on_commit with kwargs:
# request_id (UUID), status (str), alert_ids (list[UUID]).
request_cancellations_ready = Signal()
