# Data Storyteller — Backend

Python backend powering **Data Storyteller**, supporting both:

1. **Zero-Dependency Preview Server** (`preview_server.py`, port `3000`) — runs out of the box with Python 3.11+ stdlib.
2. **Django + DRF + Pandas + Plotly Server** (`manage.py`, port `8000`) — full Django Templates and Django REST Framework deployment.

## Quick Start

### Preview Server (Python 3.11+ stdlib)
```bash
python3 preview_server.py
```

### Django Server (Python 3.12+)
```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -U pip
pip install django djangorestframework pandas plotly openpyxl django-cors-headers django-environ
python manage.py migrate
python manage.py runserver
```

Copy `.env.example` to `.env` to configure optional variables (`GEMINI_API_KEY`, `ADMIN_PASSCODE`, `DJANGO_SECRET_KEY`). See the root [`../README.md`](../README.md) for full documentation and API reference.

## Tests
```bash
python manage.py test dashboard
```