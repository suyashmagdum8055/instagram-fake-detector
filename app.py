from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, session
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from datetime import datetime, timedelta
import os
import re
from functools import wraps

from database import db, User, PredictionHistory, ContactMessage
from model_utils import detector

app = Flask(__name__)

# --- Config ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.makedirs(os.path.join(BASE_DIR, 'instance'), exist_ok=True)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'instagram-detector-secret-key-2026')

# Database: use PostgreSQL if DATABASE_URL is set (e.g. on Render),
# otherwise fall back to local SQLite for easy local development.
database_url = os.environ.get('DATABASE_URL')
if database_url:
    # Render gives URLs starting with "postgres://", but SQLAlchemy needs "postgresql://"
    if database_url.startswith('postgres://'):
        database_url = database_url.replace('postgres://', 'postgresql://', 1)
    app.config['SQLALCHEMY_DATABASE_URI'] = database_url
else:
    app.config['SQLALCHEMY_DATABASE_URI'] = f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'instagram_detector.db')}"

app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=31)

# --- Init extensions ---
db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please login to access this page.'
login_manager.login_message_category = 'info'

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

# --- Rate limiting (simple in-memory) ---
failed_login_attempts = {}

def sanitize(text, max_len=200):
    if not text:
        return ''
    text = re.sub(r'[<>{}]', '', str(text))
    return text[:max_len].strip()

def validate_username(username):
    if not username or len(username) < 3:
        return False, "Username must be at least 3 characters."
    if len(username) > 30:
        return False, "Username must be at most 30 characters."
    if not re.match(r'^[a-zA-Z0-9_.]+$', username):
        return False, "Username can only contain letters, numbers, underscores, and dots."
    return True, ""

# --- Create tables ---
with app.app_context():
    db.create_all()

# =============================================================================
# ROUTES
# =============================================================================

@app.route('/')
def index():
    return render_template('index.html')


@app.route('/about')
def about():
    return render_template('about.html')


@app.route('/contact', methods=['GET', 'POST'])
def contact():
    if request.method == 'POST':
        name = sanitize(request.form.get('name', ''), max_len=100)
        email = sanitize(request.form.get('email', ''), max_len=120)
        subject = sanitize(request.form.get('subject', 'General Question'), max_len=100)
        message = sanitize(request.form.get('message', ''), max_len=2000)

        if not all([name, email, message]):
            flash('Please fill in your name, email, and message.', 'error')
            return render_template('contact.html')

        if not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', email):
            flash('Please enter a valid email address.', 'error')
            return render_template('contact.html')

        try:
            cm = ContactMessage(
                user_id=current_user.id if current_user.is_authenticated else None,
                name=name, email=email, subject=subject, message=message
            )
            db.session.add(cm)
            db.session.commit()
            flash('Your message has been sent! We will get back to you soon.', 'success')
            return redirect(url_for('contact'))
        except Exception:
            db.session.rollback()
            flash('Something went wrong sending your message. Please try again or email us directly.', 'error')

    return render_template('contact.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        identifier = sanitize(request.form.get('username', ''))
        password = request.form.get('password', '')
        remember = bool(request.form.get('remember'))
        key = f"{request.remote_addr}:{identifier}"

        # Rate limit check
        if key in failed_login_attempts:
            attempts, first_time = failed_login_attempts[key]
            if attempts >= 5:
                elapsed = (datetime.utcnow() - first_time).total_seconds()
                if elapsed < 300:
                    remaining = int(300 - elapsed)
                    flash(f'Too many failed attempts. Try again in {remaining}s.', 'error')
                    return render_template('login.html')
                else:
                    del failed_login_attempts[key]

        user = User.query.filter_by(username=identifier).first() or \
               User.query.filter_by(email=identifier).first()

        if user and user.check_password(password):
            if key in failed_login_attempts:
                del failed_login_attempts[key]
            login_user(user, remember=remember, duration=timedelta(days=31))
            user.last_login = datetime.utcnow()
            db.session.commit()
            flash('Welcome back!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        else:
            if key in failed_login_attempts:
                attempts, first_time = failed_login_attempts[key]
                failed_login_attempts[key] = (attempts + 1, first_time)
            else:
                failed_login_attempts[key] = (1, datetime.utcnow())
            remaining = max(0, 5 - failed_login_attempts[key][0])
            flash(f'Invalid credentials. {remaining} attempts remaining.', 'error')

    return render_template('login.html')


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        username = sanitize(request.form.get('username', ''))
        email = sanitize(request.form.get('email', ''))
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')

        # Validation
        if not all([username, email, password, confirm]):
            flash('All fields are required.', 'error')
            return render_template('signup.html')

        valid, msg = validate_username(username)
        if not valid:
            flash(msg, 'error')
            return render_template('signup.html')

        if not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', email):
            flash('Please enter a valid email address.', 'error')
            return render_template('signup.html')

        if password != confirm:
            flash('Passwords do not match.', 'error')
            return render_template('signup.html')

        if len(password) < 8:
            flash('Password must be at least 8 characters.', 'error')
            return render_template('signup.html')

        if not re.search(r'[A-Z]', password):
            flash('Password must contain at least one uppercase letter.', 'error')
            return render_template('signup.html')

        if not re.search(r'[0-9]', password):
            flash('Password must contain at least one number.', 'error')
            return render_template('signup.html')

        if User.query.filter_by(username=username).first():
            flash('Username already taken.', 'error')
            return render_template('signup.html')

        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'error')
            return render_template('signup.html')

        try:
            user = User(username=username, email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash('Account created! Please login.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            db.session.rollback()
            flash('Error creating account. Please try again.', 'error')

    return render_template('signup.html')


@app.route('/logout')
@login_required
def logout():
    session.clear()
    logout_user()
    flash('You have been logged out.', 'success')
    return redirect(url_for('index'))


@app.route('/predict', methods=['GET', 'POST'])
@login_required
def predict():
    if request.method == 'GET':
        return render_template('predict.html')

    try:
        # Collect form data
        username = sanitize(request.form.get('username', '')).lower()
        full_name = sanitize(request.form.get('full_name', ''))
        bio = sanitize(request.form.get('bio', ''), max_len=500)
        has_profile_pic = int(request.form.get('has_profile_pic', 0))
        is_private = int(request.form.get('is_private', 0))
        external_url = int(request.form.get('external_url', 0))
        posts = max(0, int(request.form.get('posts', 0)))
        followers = max(0, int(request.form.get('followers', 0)))
        following = max(0, int(request.form.get('following', 0)))

        if not username:
            flash('Please enter a username.', 'error')
            return render_template('predict.html')

        valid, msg = validate_username(username)
        if not valid:
            flash(msg, 'error')
            return render_template('predict.html')

        profile_data = {
            'username': username,
            'full_name': full_name,
            'bio': bio,
            'has_profile_pic': has_profile_pic,
            'is_private': is_private,
            'external_url': external_url,
            'posts': posts,
            'followers': followers,
            'following': following,
        }

        analysis = detector.analyze_profile(profile_data)

        if analysis.get('error'):
            flash(f'Analysis error: {analysis["error"]}', 'error')
            return render_template('predict.html')

        # Save to DB
        digit_ratio_u = sum(c.isdigit() for c in username) / len(username) if username else 0
        digit_ratio_f = sum(c.isdigit() for c in full_name) / len(full_name) if full_name else 0

        ph = PredictionHistory(
            user_id=current_user.id,
            username=username,
            full_name=full_name,
            bio=bio,
            profile_pic=has_profile_pic,
            username_digit_ratio=digit_ratio_u,
            fullname_words=len(full_name.split()),
            fullname_digit_ratio=digit_ratio_f,
            name_equals_username=1 if full_name.lower() == username.lower() else 0,
            description_length=len(bio),
            external_url=external_url,
            is_private=is_private,
            posts=posts,
            followers=followers,
            follows=following,
            followers_following_ratio=followers / following if following > 0 else 0,
            prediction=analysis['prediction'],
            confidence=analysis['confidence'],
            risk_score=analysis.get('risk_score', 0),
            risk_level=analysis.get('risk_level', 'Low'),
        )
        ph.set_red_flags(analysis.get('red_flags', []))
        ph.set_green_flags(analysis.get('green_flags', []))
        ph.set_recommendations(analysis.get('recommendations', []))

        db.session.add(ph)
        db.session.commit()

        return render_template('result.html',
                               profile_data=profile_data,
                               analysis=analysis,
                               prediction_id=ph.id)

    except ValueError as ve:
        flash('Please enter valid numbers for posts, followers, and following.', 'error')
        return render_template('predict.html')
    except Exception as e:
        db.session.rollback()
        flash(f'Unexpected error: {str(e)}', 'error')
        return render_template('predict.html')


@app.route('/history')
@login_required
def history():
    page = request.args.get('page', 1, type=int)
    per_page = 10
    filter_type = request.args.get('filter', 'all')
    search_q = request.args.get('search', '').strip()

    query = PredictionHistory.query.filter_by(user_id=current_user.id)
    if filter_type == 'fake':
        query = query.filter_by(prediction='Fake')
    elif filter_type == 'real':
        query = query.filter_by(prediction='Real')
    if search_q:
        query = query.filter(PredictionHistory.username.ilike(f'%{search_q}%'))

    pagination = query.order_by(PredictionHistory.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    return render_template('history.html',
                           pagination=pagination,
                           current_filter=filter_type,
                           search_query=search_q)


@app.route('/dashboard')
@login_required
def dashboard():
    uid = current_user.id
    total = PredictionHistory.query.filter_by(user_id=uid).count()
    fake_c = PredictionHistory.query.filter_by(user_id=uid, prediction='Fake').count()
    real_c = PredictionHistory.query.filter_by(user_id=uid, prediction='Real').count()
    recent = PredictionHistory.query.filter_by(user_id=uid)\
        .order_by(PredictionHistory.created_at.desc()).limit(5).all()
    stats = {
        'total': total,
        'fake': fake_c,
        'real': real_c,
        'fake_pct': round(fake_c / total * 100, 1) if total else 0,
        'recent': recent
    }
    return render_template('dashboard.html', stats=stats)


# --- API Endpoints ---

@app.route('/api/stats')
@login_required
def api_stats():
    uid = current_user.id
    total = PredictionHistory.query.filter_by(user_id=uid).count()
    fake_c = PredictionHistory.query.filter_by(user_id=uid, prediction='Fake').count()
    real_c = total - fake_c

    # 7-day chart
    days, totals, fakes = [], [], []
    for i in range(6, -1, -1):
        d = datetime.utcnow().date() - timedelta(days=i)
        start = datetime.combine(d, datetime.min.time())
        end = datetime.combine(d, datetime.max.time())
        dt = PredictionHistory.query.filter(
            PredictionHistory.user_id == uid,
            PredictionHistory.created_at.between(start, end)
        ).count()
        df = PredictionHistory.query.filter(
            PredictionHistory.user_id == uid,
            PredictionHistory.prediction == 'Fake',
            PredictionHistory.created_at.between(start, end)
        ).count()
        days.append(d.strftime('%a'))
        totals.append(dt)
        fakes.append(df)

    return jsonify({
        'total': total, 'fake': fake_c, 'real': real_c,
        'fake_pct': round(fake_c / total * 100, 1) if total else 0,
        'chart': {'days': days, 'totals': totals, 'fakes': fakes}
    })


@app.route('/api/recent')
@login_required
def api_recent():
    rows = PredictionHistory.query.filter_by(user_id=current_user.id)\
        .order_by(PredictionHistory.created_at.desc()).limit(5).all()
    result = []
    for r in rows:
        diff = datetime.utcnow() - r.created_at
        if diff.days >= 1:
            ago = f"{diff.days}d ago"
        elif diff.seconds >= 3600:
            ago = f"{diff.seconds // 3600}h ago"
        elif diff.seconds >= 60:
            ago = f"{diff.seconds // 60}m ago"
        else:
            ago = "just now"
        result.append({
            'username': r.username, 'prediction': r.prediction,
            'risk_score': round(r.risk_score, 1), 'risk_level': r.risk_level,
            'time_ago': ago
        })
    return jsonify(result)


@app.route('/api/delete/<int:pid>', methods=['DELETE'])
@login_required
def api_delete(pid):
    ph = db.session.get(PredictionHistory, pid)
    if not ph or ph.user_id != current_user.id:
        return jsonify({'error': 'Not found'}), 404
    try:
        db.session.delete(ph)
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@app.errorhandler(404)
def not_found(e):
    return render_template('error.html', code=404, msg="Page not found"), 404

@app.errorhandler(500)
def server_error(e):
    db.session.rollback()
    return render_template('error.html', code=500, msg="Internal server error"), 500


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    debug_mode = os.environ.get('FLASK_DEBUG', 'True').lower() == 'true'
    app.run(debug=debug_mode, host='0.0.0.0', port=port)
