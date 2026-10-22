"""Initialize the administrator from ADMIN_EMAIL and ADMIN_PASSWORD in .env."""
from app.main import initialize_application

initialize_application()
print("Administrator initialization complete (or an existing administrator was retained).")
