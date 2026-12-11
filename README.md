# Blood Bridge (Blood-Warrior-AI)

## Phase 1: concept and architecture
**Problem.** Thalassemia patients need blood on a recurring schedule, but donors are found one emergency at a time.
**Solution.** Forecast who is due, filter donors by hard safety rules, rank them by likelihood of saying yes, and track each unit to donation.

| Prototype shortcut | Fix |
|---|---|
| No login route, so JWT endpoints were unreachable | Register/login, hashed passwords, 8 h signed tokens |
| Donor names open to anyone; any user could read any patient | Roles and ownership checks; phone shown only after a donor accepts |
| Hardcoded secret, debug on | Environment variable, debug off |
| Model learned donation_count/10 from donation_count | Learns accept/decline from earlier invitations only |
| Ranking used exact blood group, ignoring the compatibility table | One compatibility function applied to every candidate |
| No donation interval check | 90 days (M), 120 days (F), age 18-65, 45 kg+ |
| React screens used mock data | UI calls the real API |
| Missing input validation | Validation, JSON errors, logging |

**Stack.** Flask, SQLAlchemy, SQLite, scikit-learn, plain JavaScript (no build step; replaces React).
**Flow.** Browser -> `api.py` -> `matching.py` (rules, then ranking) -> SQLite.

## Phase 2: layout
    app/__init__.py   app factory, errors, logging
    app/api.py        routes, auth, validation
    app/matching.py   compatibility, eligibility, ranking
    app/models.py     tables
    app/static/       index.html, app.js
    seed.py           synthetic demo data
    run.py            entry point
    tests/test_api.py
    requirements.txt  .env.example  Dockerfile  conftest.py

Needs Python 3.10+ (or Docker).

## Phase 4: run
    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env             # Windows: copy .env.example .env
    # put a random SECRET_KEY in .env
    python seed.py
    python run.py                    # http://localhost:5000

Docker: `docker build -t bridge . && docker run -p 5000:5000 -e SECRET_KEY=change-this-to-a-long-random-value bridge`

Demo logins (password `demo12345`): `patient@demo.in`, `donor1@demo.in` ... `donor30@demo.in`, `admin@demo.in` (coordinator).

## Smoke tests
1. `pytest -q` shows 3 passed.
2. `curl -i http://localhost:5000/api/dashboard` returns 401.
3. `curl -X POST localhost:5000/api/login -H "Content-Type: application/json" -d '{"email":"patient@demo.in","password":"demo12345"}'` returns a token.
4. Sign in as the patient and request 1 unit. The request lists invited donors.
5. Accept as one of the B+ donors (`donor1`-`donor6`) who has the invitation, then sign in as admin and choose "Mark donated". The request becomes fulfilled.

## Limits before real use
- Demo data is synthetic, so likelihood scores mean nothing until trained on real replies.
- Matching is ABO/Rh only. Repeatedly transfused patients also need antigen matching (C, E, Kell) and cross-match by the blood bank.
- Not built: e-RaktKosh integration, SMS/WhatsApp alerts (donors see invites in the app), patient-provider messaging, education content, email/phone verification, login rate limiting, data deletion, migrations.
- Real deployment needs HTTPS and a legal review under India's DPDP Act.
