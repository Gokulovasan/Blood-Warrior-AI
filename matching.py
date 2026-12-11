"""Hard eligibility rules first; ML only ranks donors who already pass them."""
from datetime import date, timedelta

from sklearn.linear_model import LogisticRegression

from .models import Match, User, db

GROUPS = ("O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+")
GAP_DAYS = {"M": 90, "F": 120}  # NBTC whole-blood interval


def compatible(donor: str, patient: str) -> bool:
    d_abo, d_rh, p_abo, p_rh = donor[:-1], donor[-1], patient[:-1], patient[-1]
    return (d_abo == "O" or set(d_abo) <= set(p_abo)) and (d_rh == "-" or p_rh == "+")


def eligible(u: User, on: date) -> bool:
    """Pre-screen only; the blood bank still checks haemoglobin and health."""
    age = (on - u.birth_date).days // 365.25
    rested = not u.last_donation or on - u.last_donation >= timedelta(days=GAP_DAYS[u.sex])
    return bool(u.available and 18 <= age <= 65 and u.weight_kg >= 45 and rested)


def features(last_donation, answered, accepted, donated, on):
    days = min((on - last_donation).days, 730) if last_donation else 730
    return [days / 730, (accepted + 1) / (answered + 2), min(donated, 20) / 20]


def history(matches):
    done = [m for m in matches if m.status != "invited"]
    return len(done), sum(m.status != "declined" for m in done), sum(m.status == "donated" for m in done)


def scorer():
    """Learn P(accept) from past replies; fall back to the smoothed accept rate."""
    X, y, seen = [], [], {}
    for m in Match.query.filter(Match.status != "invited").order_by(Match.invited_on, Match.id):
        past = seen.setdefault(m.donor_id, [])
        donated_on = [p.invited_on for p in past if p.status == "donated"]
        X.append(features(max(donated_on, default=None), *history(past), m.invited_on))
        y.append(m.status != "declined")
        past.append(m)
    if len(y) < 30 or len(set(y)) < 2:
        return lambda f: f[1]
    model = LogisticRegression().fit(X, y)
    return lambda f: float(model.predict_proba([f])[0, 1])


def invite(req, per_unit=3):
    """Invite the best donors until open units have enough live candidates."""
    filled = sum(m.status in ("accepted", "donated") for m in req.matches)
    pending = sum(m.status == "invited" for m in req.matches)
    want = max((req.units - filled) * per_unit - pending, 0)
    asked = {m.donor_id for m in req.matches}
    busy = {m.donor_id for m in Match.query.filter_by(status="accepted")}
    score, ranked = scorer(), []
    for d in User.query.filter_by(role="donor", city=req.patient.city, available=True):
        if (d.id in asked | busy or not compatible(d.blood_group, req.patient.blood_group)
                or not eligible(d, req.needed_by)):
            continue
        past = Match.query.filter_by(donor_id=d.id).all()
        ranked.append((score(features(d.last_donation, *history(past), date.today())), d))
    ranked.sort(key=lambda r: (-r[0], r[1].id))
    for s, d in ranked[:want]:
        req.matches.append(Match(donor=d, score=s))
    db.session.commit()
    return len(ranked[:want])
