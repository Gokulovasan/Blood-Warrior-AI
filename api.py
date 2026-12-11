import logging
from datetime import date, timedelta
from functools import wraps

from flask import Blueprint, abort, current_app, g, jsonify, request
from itsdangerous import BadData, URLSafeTimedSerializer
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from . import matching
from .models import BloodRequest, Match, User, db

api = Blueprint("api", __name__)
log = logging.getLogger(__name__)


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "Send a JSON object")
    return data


def text(d, key, limit=100):
    v = d.get(key)
    if not isinstance(v, str) or not v.strip() or len(v) > limit:
        abort(400, f"{key}: required, up to {limit} characters")
    return v.strip()


def number(d, key, lo, hi):
    v = d.get(key)
    if type(v) is not int or not lo <= v <= hi:
        abort(400, f"{key}: whole number from {lo} to {hi}")
    return v


def day(d, key):
    try:
        return date.fromisoformat(d.get(key))
    except (TypeError, ValueError):
        abort(400, f"{key}: use YYYY-MM-DD")


def signer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="auth")


def auth(*roles):
    def wrap(fn):
        @wraps(fn)
        def inner(*args, **kw):
            try:
                token = request.headers.get("Authorization", "").removeprefix("Bearer ")
                g.user = db.session.get(User, signer().loads(token, max_age=8 * 3600))
            except BadData:
                g.user = None
            if not g.user:
                abort(401, "Please sign in")
            if roles and g.user.role not in roles:
                abort(403, "Not allowed for your role")
            return fn(*args, **kw)
        return inner
    return wrap


def session_for(user):
    return jsonify(token=signer().dumps(user.id), role=user.role, name=user.name)


@api.post("/register")
def register():
    d = body()
    role, group = d.get("role"), d.get("blood_group")
    if role not in ("patient", "donor"):
        abort(400, "role: patient or donor")
    if group not in matching.GROUPS:
        abort(400, "blood_group: invalid")
    if d.get("consent") is not True:
        abort(400, "consent: required to store and use your details")
    password = text(d, "password", 128)
    if len(password) < 8:
        abort(400, "password: at least 8 characters")
    u = User(role=role, blood_group=group, name=text(d, "name", 80), email=text(d, "email", 120).lower(),
             phone=text(d, "phone", 15), city=text(d, "city", 60).title(),
             password=generate_password_hash(password))
    if role == "donor":
        if d.get("sex") not in matching.GAP_DAYS:
            abort(400, "sex: M or F (sets the donation interval)")
        u.sex, u.birth_date, u.weight_kg = d["sex"], day(d, "birth_date"), number(d, "weight_kg", 30, 200)
        u.last_donation = day(d, "last_donation") if d.get("last_donation") else None
        if u.last_donation and u.last_donation > date.today():
            abort(400, "last_donation: cannot be in the future")
    else:
        u.next_transfusion, u.interval_days = day(d, "next_transfusion"), number(d, "interval_days", 7, 90)
    db.session.add(u)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        abort(409, "That email is already registered")
    return session_for(u), 201


@api.post("/login")
def login():
    d = body()
    u = User.query.filter_by(email=text(d, "email", 120).lower()).first()
    if not u or not check_password_hash(u.password, text(d, "password", 128)):
        abort(401, "Wrong email or password")
    return session_for(u)


def request_view(r):
    """For the owner or coordinator; phone shows only once a donor accepts."""
    return dict(id=r.id, patient=r.patient.name, blood_group=r.patient.blood_group, units=r.units,
                needed_by=r.needed_by.isoformat(), hospital=r.hospital, status=r.status,
                matches=[dict(id=m.id, status=m.status, score=round(m.score, 2),
                              donor=m.donor.name if m.status in ("accepted", "donated") else f"Donor {m.donor_id}",
                              phone=m.donor.phone if m.status == "accepted" else None)
                         for m in r.matches])


@api.get("/dashboard")
@auth()
def dashboard():
    u = g.user
    if u.role == "donor":
        mine = Match.query.filter_by(donor_id=u.id).order_by(Match.id.desc()).all()
        return jsonify(available=u.available, eligible=matching.eligible(u, date.today()),
                       donations=sum(m.status == "donated" for m in mine),
                       invites=[dict(id=m.id, status=m.status, hospital=m.request.hospital,
                                     needed_by=m.request.needed_by.isoformat())
                                for m in mine if m.request.status == "open"])
    q = BloodRequest.query
    if u.role == "patient":
        q = q.filter_by(patient_id=u.id)
    out = dict(requests=[request_view(r) for r in q.order_by(BloodRequest.needed_by)])
    if u.role == "patient":
        out["next_transfusion"] = u.next_transfusion.isoformat()
    else:
        soon = date.today() + timedelta(days=14)
        has_open = {r.patient_id for r in BloodRequest.query.filter_by(status="open")}
        out["due"] = [dict(name=p.name, date=p.next_transfusion.isoformat())
                      for p in User.query.filter(User.role == "patient", User.next_transfusion <= soon)
                      if p.id not in has_open]
    return jsonify(out)


@api.post("/requests")
@auth("patient")
def create_request():
    d = body()
    needed = day(d, "needed_by")
    if not date.today() <= needed <= date.today() + timedelta(days=90):
        abort(400, "needed_by: today to 90 days ahead")
    if BloodRequest.query.filter_by(patient_id=g.user.id, status="open").first():
        abort(409, "You already have an open request")
    r = BloodRequest(patient=g.user, units=number(d, "units", 1, 4), needed_by=needed,
                     hospital=text(d, "hospital"))
    db.session.add(r)
    db.session.commit()
    n = matching.invite(r)
    log.info("request=%s invited=%s", r.id, n)
    return jsonify(id=r.id, invited=n), 201


@api.post("/requests/<int:rid>/<action>")
@auth("patient", "coordinator")
def request_action(rid, action):
    r = db.get_or_404(BloodRequest, rid)
    if g.user.role == "patient" and r.patient_id != g.user.id:
        abort(404, "Request not found")
    if r.status != "open":
        abort(409, "Request is closed")
    if action == "invite":
        return jsonify(invited=matching.invite(r))
    if action != "cancel":
        abort(404, "Unknown action")
    r.status = "cancelled"
    for m in r.matches:
        if m.status in ("invited", "accepted"):
            db.session.delete(m)  # withdrawn invites must not count against donors
    db.session.commit()
    return jsonify(ok=True)


@api.post("/matches/<int:mid>/<action>")
@auth("donor", "coordinator")
def match_action(mid, action):
    m = db.get_or_404(Match, mid)
    r = m.request
    donor_move = action in ("accept", "decline")
    if donor_move != (g.user.role == "donor") or action not in ("accept", "decline", "donated"):
        abort(403, "Not allowed")
    if donor_move and m.donor_id != g.user.id:
        abort(404, "Invitation not found")
    if r.status != "open" or m.status != ("invited" if donor_move else "accepted"):
        abort(409, "This invitation has already moved on")
    if action == "accept":
        if not matching.eligible(m.donor, r.needed_by):
            abort(409, "You are not eligible on that date")
        if Match.query.filter_by(donor_id=m.donor_id, status="accepted").first():
            abort(409, "You already accepted another request")
        if sum(x.status in ("accepted", "donated") for x in r.matches) >= r.units:
            abort(409, "All units are covered. Thank you")
    m.status = {"accept": "accepted", "decline": "declined", "donated": "donated"}[action]
    if action == "donated":
        m.donor.last_donation = date.today()
        if sum(x.status == "donated" for x in r.matches) >= r.units:
            r.status = "fulfilled"
            r.patient.next_transfusion = date.today() + timedelta(days=r.patient.interval_days)
            for x in r.matches:
                if x.status == "invited":
                    db.session.delete(x)
    db.session.commit()
    return jsonify(status=m.status)


@api.post("/availability")
@auth("donor")
def availability():
    v = body().get("available")
    if not isinstance(v, bool):
        abort(400, "available: true or false")
    g.user.available = v
    db.session.commit()
    return jsonify(available=v)
