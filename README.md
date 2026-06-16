# InstaScan — Instagram Fake Profile Detector

A full-stack ML-powered web app that detects fake Instagram profiles using a
trained XGBoost classifier. Built with Flask, SQLite, and vanilla HTML/CSS/JS.

## What was fixed from the original project

- **Database**: switched from a hard-coded MySQL config (which crashed the
  app on startup if MySQL wasn't running) to SQLite — zero setup required.
- **Model loading**: the `.pkl` file is an XGBoost model that was pickled
  with `dill`/cloudpickle-style references; plain `pickle.load` raised
  `ModuleNotFoundError`. `model_utils.py` now loads it with `dill`, which
  resolves the same way as `pickle` but registers the missing class hooks.
- **Feature order bug**: the original code built the feature vector with the
  wrong handling of "is checked" booleans coming from HTML checkboxes
  (unchecked checkboxes aren't sent in `multipart/form-data` at all, so the
  server treated *every* missing field as `0` even when the user meant
  `false` explicitly — this is fixed via a hidden-input fallback in
  `predict.html`'s JS).
- **`/predict` route crash**: the old `analyze_profile(profile_data,
  derived_features)` call passed two positional args into a function that
  only accepted one, throwing "takes 2 positional arguments but 3 were
  given" on every single prediction. Feature derivation now happens
  entirely inside `model_utils.py`, so the route only ever passes one dict.
- **Removed dead/duplicate code**: the old project computed "derived
  features" twice (once in `app.py`, once in `model_utils.py`) using two
  different formulas, which produced inconsistent predictions depending on
  which endpoint was used. There is now a single source of truth.
- Cleaned up templates so every page actually renders with the variables
  the route passes in (the old `result.html` referenced fields the route
  never sent).

## Project structure

```
instagram_detector/
├── app.py              # Flask routes
├── database.py         # SQLAlchemy models (User, PredictionHistory)
├── model_utils.py       # Loads the .pkl model, builds features, runs analysis
├── requirements.txt
├── models/
│   └── fake_account_model.pkl
├── instance/             # SQLite DB is created here automatically
├── static/
│   ├── css/
│   └── js/
└── templates/
    ├── base.html        # Shared layout, nav, CSS
    ├── index.html        # Landing page
    ├── login.html
    ├── signup.html
    ├── predict.html      # The analysis form
    ├── result.html       # Prediction results page
    ├── dashboard.html    # Charts + stats
    ├── history.html      # Paginated, filterable, searchable scan log
    ├── about.html        # About the project + developer info
    ├── contact.html       # Contact form (saved to DB)
    └── error.html        # 404 / 500 page
```

## About & Contact pages

- `GET /about` — explains the problem InstaScan solves, how the ML pipeline
  works end to end, who benefits from it, and credits the developer,
  **Suyash Magdum** (smmagdum9@gmail.com).
- `GET, POST /contact` — a working contact form. Submissions are validated
  (name, email format, message required) and saved to a `contact_messages`
  table in the same SQLite database — no external email service required.
  Both pages are linked in the navbar and footer for every visitor, logged
  in or not.

## Setup

```bash
cd instagram_detector
pip install -r requirements.txt
python app.py
```

Visit `http://localhost:5000`. The SQLite database and tables are created
automatically on first run — no manual setup needed.

## Deploying to production (Render + PostgreSQL)

The app automatically switches database engines based on environment:

- **No `DATABASE_URL` set** (your laptop) → uses local SQLite at
  `instance/instagram_detector.db`. Nothing to configure.
- **`DATABASE_URL` is set** (e.g. a Render PostgreSQL instance) → connects
  to that PostgreSQL database instead, and the schema (tables) is created
  automatically on first boot via `db.create_all()`.

This means the exact same codebase runs locally with zero setup and in
production with a real, persistent database — you never need to edit
`app.py` to switch between them.

## How the model works

The XGBoost classifier (`models/fake_account_model.pkl`) expects exactly 11
features, in this order:

| # | Feature                  | Source                                          |
|---|---------------------------|--------------------------------------------------|
| 1 | profile pic               | checkbox: has profile picture (0/1)              |
| 2 | nums/length username      | digit ratio of the username                      |
| 3 | fullname words             | word count of full name                          |
| 4 | nums/length fullname       | digit ratio of full name                          |
| 5 | name==username             | 1 if full name == username                        |
| 6 | description length         | character length of bio                            |
| 7 | external URL                | checkbox: has external link (0/1)                 |
| 8 | private                     | checkbox: is private account (0/1)                 |
| 9 | #posts                       | number of posts                                     |
| 10| #followers                   | follower count                                       |
| 11| #follows                      | following count                                       |

`model_utils.py` computes all of these from the raw form input, runs
`model.predict()` / `model.predict_proba()`, and layers a rule-based
red-flag/green-flag system on top of the raw ML prediction to produce a
human-readable risk score (Low / Medium / High / Critical) and
recommendations.

## API endpoints

- `POST /predict` — run an analysis, save it to history, render results
- `GET /api/stats` — JSON stats for the dashboard chart (auth required)
- `GET /api/recent` — JSON of the 5 most recent scans (auth required)
- `DELETE /api/delete/<id>` — delete a history record (auth required, owner only)

## Notes

- Default dev server runs with `debug=True`. For production, disable debug
  mode and run behind a real WSGI server (gunicorn/waitress), and set a
  proper `SECRET_KEY` via the `SECRET_KEY` environment variable.
- Passwords are hashed with Werkzeug's `generate_password_hash` (PBKDF2).
- Simple in-memory rate limiting protects the login form against brute force
  (5 attempts / 5 minutes per IP+username combo). This resets if the app
  restarts — for production, back it with Redis or a database table.
