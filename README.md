# Apex Trend$

A web-based **Pakistan Stock Exchange (PSX)** tracking and prediction platform, built as a Final Year Project at KIET University.

Browse near-real-time PSX listings, follow your own watchlist, read market news, and train a machine-learning model that predicts a stock's next-day close.

## Features
- **Live market data**: PSX listings and index values (KSE100, KSE30, KMI30) from the PSX Data Portal
- **Watchlist**: per-user watchlists with live prices and key stats
- **Prediction**: trains a scikit-learn Linear Regression model on historical closes and charts it against a moving average
- **News desk**: market news by symbol
- **Accounts**: register, login and logout with salted password hashing and server-side sessions

## Architecture (3-tier)

| Tier | Technology | Files |
|---|---|---|
| Presentation | HTML, CSS, JavaScript, Chart.js | `*.html`, `css/`, `js/` |
| Application | Python, Flask REST API | `app.py`, `psx_client.py`, `ml_predict.py`, `news_desk.py` |
| Data | MySQL | `schema.sql` (users, watchlist, password_resets) |

The browser never talks to the database. Every request goes through the Flask API, which handles authentication, fetches market data and runs the prediction model.

## How the prediction works
- Target: next-day closing price
- Features: day index, previous close, close 5 days ago, 5-day and 10-day moving averages
- Model: `sklearn.linear_model.LinearRegression`, trained per request on the chosen window (3 months to 2 years), with a chronological train/test split
- The page reports R², MAE and RMSE for the test set

> Predictions are a student project for learning purposes and are **not financial advice**.

## Run it locally
1. Start **MySQL** (for example through XAMPP).
2. Import `schema.sql` (for example in phpMyAdmin).
3. In the project folder:
   ```
   pip install -r requirements.txt
   python app.py
   ```
4. Open http://127.0.0.1:5000/

## Configuration
Settings are read from environment variables, so no secrets live in the code:

| Variable | Purpose | Default |
|---|---|---|
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | Database connection | localhost / 3306 / root / empty / apextrends |
| `APEX_SECRET` | Signs login sessions | random on each start |
| `FRONTEND_URL` | Allowed website address when hosted separately | unset |
| `APP_URL` | Base address used in password-reset links | http://127.0.0.1:5000 |
| `MAIL_USERNAME`, `MAIL_PASSWORD` | Email for password reset | unset |

## Screenshots
_Coming soon._

## Live demo
_Coming soon._

## Tech stack
Python · Flask · MySQL · scikit-learn · NumPy · JavaScript · Chart.js · HTML/CSS
