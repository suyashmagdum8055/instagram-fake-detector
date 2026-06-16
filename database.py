from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime
import json
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime, nullable=True)

    predictions = db.relationship('PredictionHistory', backref='user',
                                  lazy=True, cascade='all, delete-orphan')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class PredictionHistory(db.Model):
    __tablename__ = 'prediction_history'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)

    username = db.Column(db.String(100), nullable=False)
    full_name = db.Column(db.String(200), nullable=True)
    bio = db.Column(db.Text, nullable=True)

    profile_pic = db.Column(db.Integer, default=0)
    username_digit_ratio = db.Column(db.Float, default=0.0)
    fullname_words = db.Column(db.Integer, default=0)
    fullname_digit_ratio = db.Column(db.Float, default=0.0)
    name_equals_username = db.Column(db.Integer, default=0)
    description_length = db.Column(db.Integer, default=0)
    external_url = db.Column(db.Integer, default=0)
    is_private = db.Column(db.Integer, default=0)
    posts = db.Column(db.Integer, default=0)
    followers = db.Column(db.Integer, default=0)
    follows = db.Column(db.Integer, default=0)
    followers_following_ratio = db.Column(db.Float, default=0.0)

    prediction = db.Column(db.String(20), nullable=False)
    confidence = db.Column(db.Float, nullable=False)
    risk_score = db.Column(db.Float, nullable=False)
    risk_level = db.Column(db.String(20), nullable=False)

    red_flags = db.Column(db.Text, nullable=True)
    green_flags = db.Column(db.Text, nullable=True)
    recommendations = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def set_red_flags(self, lst): self.red_flags = json.dumps(lst)
    def get_red_flags(self): return json.loads(self.red_flags) if self.red_flags else []
    def set_green_flags(self, lst): self.green_flags = json.dumps(lst)
    def get_green_flags(self): return json.loads(self.green_flags) if self.green_flags else []
    def set_recommendations(self, lst): self.recommendations = json.dumps(lst)
    def get_recommendations(self): return json.loads(self.recommendations) if self.recommendations else []


class ContactMessage(db.Model):
    __tablename__ = 'contact_messages'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    subject = db.Column(db.String(100), nullable=False, default='General Question')
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
