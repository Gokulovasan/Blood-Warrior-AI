from datetime import date

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    role = db.Column(db.String(12), nullable=False)  # patient | donor | coordinator
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(256), nullable=False)
    phone = db.Column(db.String(15), nullable=False)
    city = db.Column(db.String(60), nullable=False)
    blood_group = db.Column(db.String(3))
    # donor only
    sex = db.Column(db.String(1))
    birth_date = db.Column(db.Date)
    weight_kg = db.Column(db.Integer)
    last_donation = db.Column(db.Date)
    available = db.Column(db.Boolean, default=True)
    # patient only
    next_transfusion = db.Column(db.Date)
    interval_days = db.Column(db.Integer)


class BloodRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.ForeignKey("user.id"), nullable=False, index=True)
    units = db.Column(db.Integer, nullable=False)
    needed_by = db.Column(db.Date, nullable=False)
    hospital = db.Column(db.String(100), nullable=False)
    status = db.Column(db.String(10), default="open")  # open | fulfilled | cancelled
    patient = db.relationship(User)
    matches = db.relationship("Match", back_populates="request")


class Match(db.Model):
    __table_args__ = (db.UniqueConstraint("request_id", "donor_id"),)
    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.ForeignKey("blood_request.id"), nullable=False)
    donor_id = db.Column(db.ForeignKey("user.id"), nullable=False, index=True)
    score = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(10), default="invited")  # invited | accepted | declined | donated
    invited_on = db.Column(db.Date, default=date.today)
    request = db.relationship(BloodRequest, back_populates="matches")
    donor = db.relationship(User)
