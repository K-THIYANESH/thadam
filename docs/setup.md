# Setup and operations

Install Python 3.11+, Node 20+, then follow Quick Start in the repository README. SQLite database file is created beside the backend package at runtime. Back up `backend/thadam.db` before resets. The reset endpoint deletes cases/evidence/audit/report records and reseeds synthetic data; do not call it on a database containing work you need to preserve.
