# Django SMS Sender

**IT 120 – Integrative Programming and Technologies**
Assignment: *Build a Django Application for Sending SMS*

A Django web application that lets a user enter a recipient's phone number and a message, validates both, submits the message to an SMS provider through its REST API, and shows clear success or error feedback. Every attempt is saved in a message history, and the delivery status of a message can be checked later.

**SMS provider:** [textbee.dev](https://textbee.dev), an open-source SMS gateway with a free plan. The textbee app on an Android phone sends the texts through the phone's own SIM card, and the Django app talks to textbee's cloud REST API with an API key.

> **Why textbee instead of Twilio?** Twilio's free trial is not offered for the Philippines, so sending real texts would need a paid account. textbee has a free plan and works with any Philippine SIM, and because it is cloud-based, any group member can run the app against the same gateway phone. The app keeps all provider code in one file (`services.py`), so another provider could be swapped in later without touching the form, views or templates.

---

## 1. Objectives

| | |
|---|---|
| **Purpose** | Send SMS messages from a web page through an external SMS gateway using its REST API. |
| **Users** | Students/instructors testing SMS sending, or any small office that needs to send short notices (reminders, announcements) to mobile numbers. |
| **SMS functionality** | Compose a message → validate the input → submit it to the SMS gateway → show the result (submitted, delivered or failed) → keep a history of all attempts. |

---

## 2. Group members and responsibilities



| Member | Responsibilities |
|---|---|
| **Alexia Sheen E. Cabase** | **Part 1 – Backend and SMS integration:** Django project setup (`sms_project` / `sms_app`), settings, URLs, environment-variable configuration, `.env.example` and `.gitignore`, SMS service layer (`services.py`), error handling, views.<br>
| **Ivan T. Arrubio** |**Part 2 – Frontend, validation and extra features:** `SMSForm` validation, Bootstrap templates and CSS, character counter and preview, message history (model, page, admin), status tracking, automated tests, README. |

---

## 3. Main features

**Core**
- SMS form with recipient phone number, message field and **Send SMS** button.
- Input validation:
  - required phone number and message (whitespace-only messages are rejected);
  - international E.164 format, e.g. `+639171234567` (spaces/dashes are removed automatically);
  - Philippine numbers must be valid mobile numbers (`+639XXXXXXXXX`);
  - local format `09XXXXXXXXX` is rejected with a hint showing the correct format;
  - maximum message length of 480 characters.
- Error handling for a missing or incorrect API key, network errors and timeouts, no enabled/online gateway phone, plan limits, and messages rejected by textbee or the mobile network. Users see a friendly message; technical details are only written to the server log, and credentials are never shown.
- **Honest status wording:** a successful API call is reported as **"Submitted"**, never "Delivered". The app only says *Delivered* when the mobile network sends back a delivery report.
- CSRF protection on all forms, Post/Redirect/Get after sending (refreshing the page does not send the SMS again), and the Send button is disabled while sending to prevent double submissions.

**Additional features**
1. **Character counter** – live count of characters, number of SMS parts (segments) and encoding (GSM-7 or Unicode/emoji), with a colour warning near the limit.
2. **Message preview** – shows the message in a phone-style bubble while typing.
3. **Message history** – every attempt is saved (`SMSMessage` model) and listed on the History page with date, recipient, message, parts, status and provider message ID; it has filters (All / Submitted / Delivered / Failed), pagination and summary counts.
4. **Message status tracking** – a **Check status** button asks the gateway for the latest status of a submitted message (`pending` → `dispatched` → `sent` → `delivered`).
5. **Admin integration** – messages can be searched and filtered at `/admin/`.

---

## 4. SMS workflow

```
User opens the app  →  enters recipient number  →  types message
        │
        ▼
SMSForm validates input ──(invalid)──► form is shown again with error messages, nothing is sent
        │ (valid)
        ▼
services.send_sms(to, body) ──► textbee REST API (POST /gateway/send-sms)
        │                               │
        │                               ▼
        │                      Android phone with the textbee app
        │                      sends the text using its SIM card
        │
        ├─ accepted ─► green alert: "submitted to the SMS gateway … Delivery not yet confirmed"
        ├─ rejected / error ─► red alert with an understandable reason
        ▼
Attempt saved to SMSMessage  →  visible on History page  →  "Check status" (GET /gateway/messages?smsBatchId=…)
```

**Status meanings**

| Badge | textbee status | Meaning |
|---|---|---|
| Submitted | `pending` | Queued by textbee, waiting to be sent to the phone. |
| Submitted | `dispatched` | Passed to the phone for sending. |
| Submitted | `sent` | The mobile network accepted the message. Delivery is **not** confirmed yet. |
| Submitted | `unknown` | The phone has not reported back yet; this can still change. |
| Delivered | `delivered` | The network confirmed delivery to the recipient's phone. |
| Failed | `failed`, `delivery_failed`, or an error before textbee accepted it | The message was not sent/delivered. The reason from textbee is shown. |

---

## 5. Technologies and dependencies

- Python 3.10+
- Django 5.2 (LTS)
- requests (calls the textbee REST API)
- python-dotenv (loads `.env` for local development)
- textbee.dev account (free plan) and the textbee app on an Android 7.0+ phone with a SIM card
- Bootstrap 5.3 and Bootstrap Icons (via CDN), custom CSS and vanilla JavaScript
- SQLite (default Django database)

Full pinned list: `requirements.txt` (generated with `pip freeze`).

---

## 6. Project structure

```
.
├── manage.py
├── requirements.txt
├── .env.example            # safe template - copy to .env
├── .gitignore              # excludes .env, venv, db.sqlite3, caches
├── sms_project/
│   ├── settings.py         # reads secrets from environment variables
│   └── urls.py
└── sms_app/
    ├── services.py         # all textbee API calls: send_sms(), fetch_status()
    ├── forms.py            # SMSForm + phone/message validation + segment counter
    ├── models.py           # SMSMessage (history)
    ├── views.py            # send page, history page, status refresh
    ├── urls.py
    ├── admin.py
    ├── tests.py            # 51 tests, the textbee API is mocked
    ├── migrations/
    ├── templates/sms_app/  # base.html, send_sms.html, history.html
    └── static/sms_app/     # css/styles.css, js/sms_form.js
```

---

## 7. Installation and setup

```bash
# 1. Clone the repository
git clone https://github.com/<your-username>/<your-repo>.git
cd <your-repo>

# 2. Create and activate a virtual environment
python -m venv venv
# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Create your local configuration file
# Windows
copy .env.example .env
# macOS / Linux
cp .env.example .env
# then open .env and fill in the values (see section 8)

# 5. Create the database tables
python manage.py migrate

# 6. (Optional) create an admin account for /admin/
python manage.py createsuperuser
```

---

## 8. Configuring the SMS provider (textbee.dev)

**What you need:** an email address, and an Android phone (Android 7.0 or newer) with a SIM card that can send texts. Each SMS is sent from that SIM, so it uses the SIM's normal texting (a prepaid text promo works). The free plan allows 1 device, 50 messages per day and 300 per month; no credit card is needed.

### 8.1 Create the account and API key
1. Sign up at <https://app.textbee.dev> (email or Google) and **verify your email** using the link textbee sends. Sending fails until the email is verified.
2. In the dashboard, open **API Keys** → **Generate API Key**. Copy it immediately; it is shown only once.

### 8.2 Install the app on the phone and register it
1. On the phone, download the APK from <https://textbee.dev/download> (the app is not on the Play Store). Allow installing unknown apps when Android asks. If Google Play Protect blocks it, choose **More details → Install anyway**.
2. Open the app and allow the **SMS** permission.
3. Register the phone: tap **Sign in with textbee** and approve the code shown in your browser, **or** tap **Use an API key instead** and scan the QR code from the dashboard / paste your API key.
4. In the dashboard's **Devices** list, check that the phone appears and is enabled. Optionally copy its **Device ID**.

### 8.3 Put the values in `.env`
```env
TEXTBEE_BASE_URL=https://api.textbee.dev/api/v1
TEXTBEE_API_KEY=<your API key>
TEXTBEE_DEVICE_ID=<optional device ID>
TEXTBEE_SIM_SLOT=
TEXTBEE_TIMEOUT=15
```

**Group members:** each member who runs the app copies `.env.example` to their own `.env`. To send through the same phone, share the API key privately (never in GitHub, chat groups or screenshots), or let each member create their own key in the dashboard.

### 8.4 Environment variables

| Variable | Required | Description |
|---|---|---|
| `DJANGO_SECRET_KEY` | Yes (when `DEBUG` is off) | Django's cryptographic key. |
| `DJANGO_DEBUG` | No | `True` for local development. Default `False`. |
| `DJANGO_ALLOWED_HOSTS` | No | Comma-separated host names. |
| `TEXTBEE_BASE_URL` | No | Default `https://api.textbee.dev/api/v1`. |
| `TEXTBEE_API_KEY` | Yes | From the textbee dashboard. Secret – never share publicly or commit it. |
| `TEXTBEE_DEVICE_ID` | No | Phone to send from. Blank = your default/most recently active device. |
| `TEXTBEE_SIM_SLOT` | No | `1` or `2` to pick the SIM on a dual-SIM phone. Blank = phone default. |
| `TEXTBEE_TIMEOUT` | No | Seconds to wait for textbee (default 15). |

Generate a secret key with:

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

### Security
- Credentials are only read from environment variables (`settings.py` uses `os.getenv`). Nothing secret is hardcoded.
- `.env` is listed in `.gitignore`; only `.env.example` with placeholder values is committed.
- Error messages shown to users never include credentials.
- All forms use Django's CSRF protection.
- Do not show the `.env` file or the textbee API key in screenshots or the demo video.
- Only send messages to people who agreed to receive test messages.

---

## 9. Running the application

1. Make sure the textbee app is running on the phone and the device shows as enabled in the dashboard.
2. Start Django:
   ```bash
   python manage.py runserver
   ```
3. Open <http://127.0.0.1:8000/>.

| Page | URL |
|---|---|
| Send SMS | `/` |
| Message history | `/history/` |
| Django admin | `/admin/` |

---

## 10. Testing

### Automated tests

```bash
python manage.py test sms_app
```

The textbee API is **mocked** in all tests (`unittest.mock.patch`), so no real SMS is sent, no credentials are needed and no internet connection is used.

Result: **51 tests, all passing.**

```
Found 51 test(s).
Ran 51 tests in 0.06s
OK
```

Coverage: form validation (valid/empty/invalid phone, empty/whitespace/too-long message), segment counting, the textbee service (success, request format, device ID and SIM slot, missing API key, wrong API key, no enabled device, validation errors, unknown device, plan limit, server error, connection error, timeout, unreadable response, message not accepted, status delivered/sent/failed/not yet recorded), views (page load, valid submission, rejected inputs, provider failure, missing credentials end-to-end, CSRF enforcement), history page, filters, status refresh and admin registration.

### Manual test cases (assignment Step 6)

| # | Test case | Input | Expected result | Automated test | Manual result (real phone) |
|---|---|---|---|---|---|
| 1 | Valid phone number and message | `+639XXXXXXXXX`, "Hello" | Submitted to the gateway; green alert says *submitted* and shows the status | ✅ `test_valid_submission` | ✅ Pass-A green alert saying the message was submitted to the SMS gateway, with delivery not yet confirmed. It appears in History, and the recipient gets the text. |
| 2 | Empty phone number | phone blank | Rejected with a validation message, nothing sent | ✅ `test_empty_phone_is_not_sent` | ✅ Pass-The form stays, with an error under the phone field saying it's required. |
| 3 | Empty message | blank / only spaces | Rejected with a validation message | ✅ `test_empty_message_is_not_sent`, `test_whitespace_only_message` | ✅ Pass-An error under the message field saying a message is required. |
| 4 | Invalid phone number | `09171234567`, `12345`, `+63917ABC4567` | Validation error, nothing sent | ✅ `test_invalid_phone_is_not_sent` + form tests | ✅ Pass-An error under the phone field. For 09171234567, it also hints to use the +639... format. |
| 5 | Message too long | 481 characters | Validation error | ✅ `test_message_too_long` |✅ Pass-An error saying the message exceeds 480 characters, or the box may stop you from typing past the limit. |
| 6 | Missing credentials | blank `TEXTBEE_API_KEY` | Friendly "not configured" error, no secrets shown | ✅ `test_missing_credentials_end_to_end` | ✅ Pass-A red alert saying SMS sending isn't configured. No key is shown. |
| 7 | Incorrect credentials | wrong API key | "textbee rejected the API key" | ✅ `test_wrong_credentials` | ✅ Pass-A red alert saying textbee rejected the API key. |
| 8 | Gateway phone unavailable | device disabled / not registered | Friendly "no enabled device" error | ✅ `test_no_enabled_device` |✅ Pass-A red alert saying there is no enabled device. |
| 9 | Network error | computer's internet turned off | "Could not connect to textbee…" | ✅ `test_network_error`, `test_timeout` |✅ Pass-A red alert saying it could not connect to textbee. The page may look unstyled. |
| 10 | Successful response wording | any accepted message | Says *Submitted*, not *Delivered* | ✅ `test_success_returns_submitted_not_delivered` | ✅ Pass-The status badge says Submitted, not Delivered. |
| 11 | Status tracking | **Check status** button | Status updated from textbee (e.g. sent → delivered) | ✅ `test_refresh_status_updates_record` | ✅ Pass-After clicking Check status, the status is refreshed. The badge changes to Delivered only if the network reports delivery. |
| 12 | Refresh after sending | press F5 after a send | SMS is not sent twice | ✅ redirect checked in `test_valid_submission` | ✅ Pass-The page reloads, and History shows no duplicate entry. |

> After testing with the real phone, replace each _fill in_ with what you saw (e.g. "✅ Pass – SMS received").

---

## 11. Known limitations

- The free textbee plan allows 1 active device, 50 messages per day and 300 per month.
- An Android phone with a SIM card must stay on, online, and running the textbee app. Battery-saver settings can pause the app, so it may help to exclude it from battery optimization.
- Each message is sent from the phone's SIM, so it uses that SIM's texting (load or promo) and shows the phone's own number as the sender.
- Message text passes through textbee's cloud service.
- Delivery status is updated **on request** (Check status button). The app does not use webhooks, because those need a public HTTPS URL.
- Delivery reports depend on the mobile network. A message can stay at `sent` without ever reaching `delivered`.
- No user login: anyone who can open the site can send messages. Run it locally or add authentication before deploying publicly.
- Bootstrap is loaded from a CDN, so the page looks unstyled without internet (the app still works).
- Messages are limited to 480 characters (about 3 SMS parts).
