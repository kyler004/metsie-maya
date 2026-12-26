"""Extension signals decoupling donor erasure and portability export from downstream apps."""

from django.dispatch import Signal

# Fired inside erase_donor_account()'s transaction with kwargs: user, now.
donor_erasing = Signal()

# Fired inside export_donor_data() with kwargs: user.
# Receivers may return a dict with optional keys: "alerts", "pledges", "donations" (list values).
donor_export_collect = Signal()
