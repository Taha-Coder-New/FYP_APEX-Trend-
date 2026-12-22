from flask import Flask, jsonify, request, session, send_from_directory
from flask_cors import CORS
from flask_mail import Mail, Message
from werkzeug.security import generate_password_hash, check_password_hash
import os
import re
import mysql.connector
from itsdangerous import URLSafeTimedSerializer

from ml_predict import train_linear_regression
from news_desk import fetch_news_desk
from psx_client import fetch_company, fetch_history, fetch_indices, fetch_snapshot, fetch_tv_ratings

app = Flask(__name__, static_folder=".", static_url_path="")
app.secret_key = os.environ.get("APEX_SECRET") or os.urandom(24).hex()
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
FRONTEND_URL = os.environ.get("FRONTEND_URL", "")
CORS(
    app,
    origins=[re.compile(r"^http://(localhost|127\.0\.0\.1)(:\d+)?$")] + ([FRONTEND_URL] if FRONTEND_URL else []),
    supports_credentials=True,
)
if FRONTEND_URL:
    app.config["SESSION_COOKIE_SAMESITE"] = "None"
    app.config["SESSION_COOKIE_SECURE"] = True

app.config["MAIL_SERVER"] = "smtp.gmail.com"
app.config["MAIL_PORT"] = 587
app.config["MAIL_USE_TLS"] = True
app.config["MAIL_USERNAME"] = os.environ.get("MAIL_USERNAME", "your_email@gmail.com")
app.config["MAIL_PASSWORD"] = os.environ.get("MAIL_PASSWORD", "your_app_password")
mail = Mail(app)
serializer = URLSafeTimedSerializer(app.secret_key)

MA_PERIODS = {"1m": 7, "3m": 14, "6m": 20, "ytd": 20, "1y": 50, "2y": 100, "5y": 100, "all": 100}


def get_db():
    host = os.environ.get("DB_HOST", "localhost")
    config = {
        "host": host,
        "port": int(os.environ.get("DB_PORT", "3306")),
        "user": os.environ.get("DB_USER", "root"),
        "password": os.environ.get("DB_PASSWORD", os.environ.get("MYSQL_PASSWORD", "")),
        "database": os.environ.get("DB_NAME", "apextrends"),
    }
    if host not in ("localhost", "127.0.0.1"):
        config["ssl_disabled"] = False
    return mysql.connector.connect(**config)


def current_user_id():
    return session.get("user_id")


def login_required_user():
    user_id = current_user_id()
    if not user_id:
        return None, (jsonify({"success": False, "message": "Please log in first."}), 401)
    return user_id, None


@app.route("/")
def serve_home():
    return send_from_directory(".", "index.html")


@app.route("/health")
def health():
    return jsonify({"ok": True, "service": "Apex Trend$", "news": True})


@app.route("/api/health")
def api_health():
    return health()


@app.route("/indices")
@app.route("/api/indices")
def get_indices():
    try:
        payload = fetch_indices()
        return jsonify(payload["indices"])
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502


@app.route("/stocks")
@app.route("/api/stocks")
def get_stocks():
    try:
        payload = fetch_snapshot()
        stocks = []
        for item in payload["stocks"]:
            pct = item.get("change_pct")
            stocks.append(
                {
                    "symbol": item["symbol"],
                    "name": item["name"],
                    "sector": item.get("listed_in") or item.get("sector") or "",
                    "market_cap": item.get("market_cap"),
                    "price": item["price"],
                    "high": item.get("high"),
                    "low": item.get("low"),
                    "change": f"{pct}%" if pct is not None else "0%",
                    "change_pct": pct,
                    "volume": item.get("volume_avg_30d"),
                }
            )
        pending = sum(1 for row in stocks if row.get("high") is None or row.get("low") is None)
        return jsonify(
            {
                "source": payload["source"],
                "fetched_at": payload["fetched_at"],
                "count": payload["count"],
                "cache_seconds": payload["cache_seconds"],
                "ohlc_pending": pending,
                "stocks": stocks,
            }
        )
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502


@app.route("/company/<symbol>")
@app.route("/api/company/<symbol>")
def get_company(symbol):
    try:
        return jsonify(fetch_company(symbol))
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502


@app.route("/news-desk")
@app.route("/api/news")
def get_news_desk():
    try:
        symbol = (request.args.get("symbol") or "").strip()
        return jsonify(fetch_news_desk(symbol or None))
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502


@app.route("/ratings/<symbol>")
@app.route("/api/ratings/<symbol>")
def get_ratings(symbol):
    try:
        return jsonify(fetch_tv_ratings(symbol))
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502


@app.route("/stock/<symbol>")
@app.route("/api/stock/<symbol>")
def get_stock(symbol):
    try:
        period = request.args.get("period", "1y")
        history = fetch_history(symbol, period)
        return jsonify(history)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502


@app.route("/predict/<symbol>")
@app.route("/api/predict/<symbol>")
def predict_stock(symbol):
    try:
        period = request.args.get("period", "1y")
        history = fetch_history(symbol, period)
        ma_period = MA_PERIODS.get(period, 20)
        result = train_linear_regression(
            symbol=history["symbol"],
            dates=history["dates"],
            closes=history["prices"],
            ma_period=ma_period,
        )
        result["name"] = history.get("name")
        result["history_source"] = history.get("source")
        result["ticker"] = history.get("ticker")
        result["period"] = period
        return jsonify(result)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/register", methods=["POST"])
def register():
    try:
        data = request.get_json() or {}
        name = (data.get("name") or "").strip()
        email = (data.get("email") or "").strip()
        password = data.get("password") or ""
        if not name or not email or not password:
            return jsonify({"success": False, "message": "Please fill in all fields!"})
        hashed = generate_password_hash(password)
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "INSERT INTO users (name, email, password) VALUES (%s, %s, %s)",
            (name, email, hashed),
        )
        db.commit()
        cursor.close()
        db.close()
        return jsonify({"success": True, "message": "Account created successfully!"})
    except mysql.connector.IntegrityError:
        return jsonify({"success": False, "message": "Email already exists!"})
    except Exception as exc:
        return jsonify({"success": False, "message": str(exc)})


@app.route("/login", methods=["POST"])
def login():
    try:
        data = request.get_json() or {}
        email = (data.get("email") or "").strip()
        password = data.get("password") or ""
        db = get_db()
        cursor = db.cursor(dictionary=True)
        cursor.execute(
            "SELECT * FROM users WHERE email=%s",
            (email,),
        )
        user = cursor.fetchone()
        cursor.close()
        db.close()
        if not user or not check_password_hash(user["password"], password):
            return jsonify({"success": False, "message": "Invalid email or password!"})
        session["user_id"] = user["id"]
        session["user_name"] = user["name"]
        return jsonify({"success": True, "id": user["id"], "name": user["name"]})
    except Exception as exc:
        return jsonify({"success": False, "message": str(exc)})


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"success": True})


@app.route("/me")
def me():
    if session.get("user_id"):
        return jsonify({"logged_in": True, "id": session["user_id"], "name": session["user_name"]})
    return jsonify({"logged_in": False})


@app.route("/forgot-password", methods=["POST"])
def forgot_password():
    mail_user = app.config["MAIL_USERNAME"]
    if not mail_user or mail_user == "your_email@gmail.com":
        return jsonify({
            "success": False,
            "message": "Email reset is not configured on this PC. Ask the admin to set MAIL_USERNAME.",
        })
    try:
        data = request.get_json() or {}
        email = (data.get("email") or "").strip()
        db = get_db()
        cursor = db.cursor()
        cursor.execute("SELECT * FROM users WHERE email=%s", (email,))
        user = cursor.fetchone()
        if not user:
            cursor.close()
            db.close()
            return jsonify({"success": False, "message": "Email not found!"})
        token = serializer.dumps(email, salt="password-reset")
        cursor.execute(
            "INSERT INTO password_resets (email, token, expires_at) VALUES (%s, %s, DATE_ADD(NOW(), INTERVAL 1 HOUR))",
            (email, token),
        )
        db.commit()
        cursor.close()
        db.close()
        reset_link = f"{os.environ.get('APP_URL', 'http://127.0.0.1:5000')}/reset-password.html?token={token}"
        msg = Message(
            "Password Reset - Apex Trend$",
            sender=mail_user,
            recipients=[email],
        )
        msg.body = f"Click the link below to reset your password:\n\n{reset_link}\n\nThis link expires in 1 hour."
        mail.send(msg)
        return jsonify({"success": True, "message": "Reset link sent to your email!"})
    except Exception as exc:
        return jsonify({"success": False, "message": str(exc)})


@app.route("/reset-password", methods=["POST"])
def reset_password():
    try:
        data = request.get_json() or {}
        token = data.get("token")
        new_password = generate_password_hash(data.get("password") or "")
        email = serializer.loads(token, salt="password-reset", max_age=3600)
        db = get_db()
        cursor = db.cursor()
        cursor.execute("UPDATE users SET password=%s WHERE email=%s", (new_password, email))
        cursor.execute("DELETE FROM password_resets WHERE email=%s", (email,))
        db.commit()
        cursor.close()
        db.close()
        return jsonify({"success": True, "message": "Password reset successfully!"})
    except Exception as exc:
        return jsonify({"success": False, "message": str(exc)})


@app.route("/watchlist", methods=["GET"])
def get_watchlist():
    user_id, err = login_required_user()
    if err:
        return err
    try:
        db = get_db()
        cursor = db.cursor(dictionary=True)
        cursor.execute("SELECT * FROM watchlist WHERE user_id=%s ORDER BY added_at DESC", (user_id,))
        watchlist = cursor.fetchall()
        cursor.close()
        db.close()
        for row in watchlist:
            if row.get("added_at"):
                row["added_at"] = row["added_at"].isoformat()
        return jsonify(watchlist)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/watchlist/add", methods=["POST"])
def add_watchlist():
    user_id, err = login_required_user()
    if err:
        return err
    try:
        data = request.get_json() or {}
        symbol = (data.get("symbol") or "").strip().upper()
        company_name = (data.get("company_name") or symbol).strip()
        if not symbol:
            return jsonify({"success": False, "message": "Please select a stock!"})
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "INSERT INTO watchlist (user_id, symbol, company_name) VALUES (%s, %s, %s)",
            (user_id, symbol, company_name),
        )
        db.commit()
        cursor.close()
        db.close()
        return jsonify({"success": True, "message": "Added to watchlist!"})
    except mysql.connector.IntegrityError:
        return jsonify({"success": False, "message": "Already in your watchlist."})
    except Exception as exc:
        return jsonify({"success": False, "message": str(exc)})


@app.route("/watchlist/remove", methods=["POST"])
def remove_watchlist():
    user_id, err = login_required_user()
    if err:
        return err
    try:
        data = request.get_json() or {}
        symbol = (data.get("symbol") or "").strip().upper()
        db = get_db()
        cursor = db.cursor()
        cursor.execute(
            "DELETE FROM watchlist WHERE user_id=%s AND symbol=%s",
            (user_id, symbol),
        )
        db.commit()
        cursor.close()
        db.close()
        return jsonify({"success": True, "message": "Removed from watchlist!"})
    except Exception as exc:
        return jsonify({"success": False, "message": str(exc)})


if __name__ == "__main__":
    print("Open the website at http://127.0.0.1:5000/  (keep this window open)")
    app.run(debug=os.environ.get("APEX_DEBUG", "1") == "1", host="127.0.0.1", port=5000)
