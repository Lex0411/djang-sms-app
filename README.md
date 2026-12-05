# Django SMS Sender

IT 120 – Build a Django Application for Sending SMS.

Work in progress: backend and SMS integration using textbee.dev (https://textbee.dev).

Quick start:

```bash
python -m venv venv && venv\Scripts\activate   # Windows (use source venv/bin/activate on macOS/Linux)
pip install -r requirements.txt
copy .env.example .env                          # then fill in your textbee API key
python manage.py migrate
python manage.py runserver
```
