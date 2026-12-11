"""Synthetic demo data. Never mix with real patient or donor records."""
import os
import random
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

from app import create_app, matching
from app.models import BloodRequest, Match, User, db


def seed():
    if User.query.first():
        return print("Database already has data; skipped.")
    rnd, today = random.Random(7), date.today()
    pw = generate_password_hash(os.getenv("SEED_PASSWORD") or "demo12345")

    def user(role, name, email, **kw):
        u = User(role=role, name=name, email=email, password=pw, phone="0000000000", city="Chennai", **kw)
        db.session.add(u)
        return u

    user("coordinator", "Coordinator", "admin@demo.in")
    patient = user("patient", "Demo Patient", "patient@demo.in", blood_group="B+",
                   next_transfusion=today + timedelta(days=10), interval_days=21)
    donors = [user("donor", f"Demo Donor {i}", f"donor{i}@demo.in",
                   blood_group="B+" if i <= 6 else rnd.choice(matching.GROUPS), sex=rnd.choice("MF"),
                   birth_date=today - timedelta(days=rnd.randint(20, 50) * 366), weight_kg=rnd.randint(50, 85),
                   last_donation=today - timedelta(days=rnd.randint(130, 600))) for i in range(1, 31)]
    start = today - timedelta(days=400)
    for k in range(4):  # reply history for the ranking model
        past = BloodRequest(patient=patient, units=1, needed_by=start + timedelta(days=60 * k),
                            hospital="Demo Hospital", status="fulfilled")
        for i, d in enumerate(donors):
            yes = rnd.random() < 0.15 + 0.7 * (i % 5) / 4
            past.matches.append(Match(donor=d, score=0.5, status="accepted" if yes else "declined",
                                      invited_on=past.needed_by))
        db.session.add(past)
    db.session.commit()
    print("Seeded: admin@demo.in, patient@demo.in, donor1..30@demo.in")


if __name__ == "__main__":
    with create_app().app_context():
        seed()
