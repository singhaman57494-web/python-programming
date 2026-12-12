import secrets
import os
from flask_mail import Mail, Message
from datetime import datetime, timedelta, timezone
from werkzeug.security import generate_password_hash, check_password_hash
import math

from flask import Flask, jsonify, request, session
from flask_cors import CORS 
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from dotenv import load_dotenv
load_dotenv()

from config import Config
from extensions import db
import models

app = Flask(__name__)
app.config.from_object(Config)

app.config.update(
    MAIL_SERVER=os.getenv("MAIL_SERVER", "smtp.gmail.com"),
    MAIL_PORT=int(os.getenv("MAIL_PORT", 587)),
    MAIL_USE_TLS=os.getenv("MAIL_USE_TLS", "True").lower() == "true",
    MAIL_USE_SSL=False,
    MAIL_USERNAME=os.getenv("MAIL_USERNAME"),
    MAIL_PASSWORD=os.getenv("MAIL_PASSWORD"),
    MAIL_DEFAULT_SENDER=os.getenv("MAIL_DEFAULT_SENDER") or os.getenv("MAIL_USERNAME")
)

mail = Mail(app)

frontend_origin = os.getenv(
    "FRONTEND_ORIGIN",
    "http://127.0.0.1:5500"
)

CORS(
    app,
    resources={
        r"/transactions.*": {
            "origins": frontend_origin
        },
        r"/auth/.*": {
            "origins": frontend_origin
        },
        r"/budget.*": {
            "origins": frontend_origin
        }
    },
    supports_credentials=True
)

is_production = frontend_origin.startswith("https://")

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=is_production,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_PERMANENT=False,
    PERMANENT_SESSION_LIFETIME=0
)


app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="None" if is_production else "Lax",
    SESSION_COOKIE_SECURE=is_production,
    PERMANENT_SESSION_LIFETIME=3600
)

db.init_app(app)

with app.app_context():
    db.create_all()

with app.app_context():
    db.session.execute(text("""
        ALTER TABLE transactions
        ADD COLUMN IF NOT EXISTS user_id INTEGER
        REFERENCES users(id)
    """))

    db.session.execute(text("""
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS monthly_budget FLOAT
    """))

    db.session.execute(text("""
        ALTER TABLE password_reset_otps
        ADD COLUMN IF NOT EXISTS reset_token_hash VARCHAR(255)
    """))

    db.session.execute(text("""
        ALTER TABLE password_reset_otps
        ADD COLUMN IF NOT EXISTS reset_token_expires_at TIMESTAMPTZ
    """))
    db.session.commit()

def login_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "Please login first"}), 401

        return func(*args, **kwargs)

    return wrapper


@app.route("/auth/signup", methods=["POST"])
def signup():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON data"}), 400

    name = data.get("name")
    email = data.get("email")
    password = data.get("password")

    if not all(isinstance(x, str) for x in [name, email, password]):
        return jsonify({"error": "Invalid signup details"}), 400

    name = name.strip()
    email = email.strip().lower()

    if not name or not email or not password:
        return jsonify({"error": "All fields are required"}), 400

    if len(name) > 100 or len(email) > 120:
        return jsonify({"error": "Name or email is too long"}), 400

    if "@" not in email or "." not in email:
        return jsonify({"error": "Enter a valid email"}), 400

    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400

    if models.User.query.filter_by(email=email).first():
        return jsonify({"error": "Email already registered"}), 409

    otp = str(secrets.randbelow(900000) + 100000)
    now = datetime.now(timezone.utc)

    pending = models.SignupOTP.query.filter_by(email=email).first()

    try:
        if pending:
            pending.name = name
            pending.password_hash = generate_password_hash(password)
            pending.otp_hash = generate_password_hash(otp)
            pending.expires_at = now + timedelta(minutes=5)
            pending.attempts = 0
            pending.created_at = now
        else:
            pending = models.SignupOTP(
                name=name,
                email=email,
                password_hash=generate_password_hash(password),
                otp_hash=generate_password_hash(otp),
                expires_at=now + timedelta(minutes=5),
                attempts=0
            )
            db.session.add(pending)

        # Save pending OTP before sending email
        db.session.commit()

        msg = Message(
            subject="Expense Tracker - Signup OTP",
            recipients=[email],
            body=f"Your signup OTP is {otp}. It is valid for 5 minutes."
        )

        mail.send(msg)

        return jsonify({
            "message": "OTP sent to your email. Please verify it."
        }), 200

    except Exception:
        db.session.rollback()

        app.logger.exception("Signup OTP sending failed")

        # Remove pending record if email delivery fails
        try:
            failed_pending = models.SignupOTP.query.filter_by(
                email=email
            ).first()

            if failed_pending:
                db.session.delete(failed_pending)
                db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.exception("Failed to clean up pending signup OTP")

        return jsonify({
            "error": "Could not send OTP. Please try again."
        }), 500

@app.route("/auth/verify-otp", methods=["POST"])
def verify_signup_otp():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON data"}), 400

    email = data.get("email")
    otp = data.get("otp")

    if not isinstance(email, str) or not isinstance(otp, str):
        return jsonify({"error": "Email and OTP are required"}), 400

    email = email.strip().lower()
    otp = otp.strip()

    if len(otp) != 6 or not otp.isdigit():
        return jsonify({"error": "Invalid OTP"}), 400

    pending = models.SignupOTP.query.filter_by(email=email).first()

    if not pending:
        return jsonify({"error": "OTP not found. Please signup again."}), 404

    now = datetime.now(timezone.utc)

    if pending.expires_at <= now:
        db.session.delete(pending)
        db.session.commit()
        return jsonify({"error": "OTP expired. Please signup again."}), 400

    if pending.attempts >= 5:
        db.session.delete(pending)
        db.session.commit()
        return jsonify({"error": "Too many attempts. Please signup again."}), 429

    if not check_password_hash(pending.otp_hash, otp):
        pending.attempts += 1

        if pending.attempts >= 5:
            db.session.delete(pending)

        db.session.commit()
        return jsonify({"error": "Incorrect OTP"}), 400

    new_user = models.User(
        name=pending.name,
        email=pending.email,
        password_hash=pending.password_hash
    )

    try:
        db.session.add(new_user)
        db.session.delete(pending)
        db.session.commit()

        return jsonify({
            "message": "Email verified! Account created successfully."
        }), 201

    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Email already registered"}), 409

    except Exception:
        db.session.rollback()
        app.logger.exception("OTP verification failed")
        return jsonify({"error": "Could not verify OTP"}), 500

@app.route("/auth/forgot-password", methods=["POST"])
def forgot_password():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid data"}), 400

    email = data.get("email")

    if not isinstance(email, str) or not email.strip():
        return jsonify({"error": "Email is required"}), 400

    email = email.strip().lower()

    user = models.User.query.filter_by(email=email).first()

    # Same response whether the account exists or not

    if not user:
        return jsonify({
            "message": "If the account exists, a reset OTP will be sent."
        }), 200

    now = datetime.now(timezone.utc)

    pending = models.PasswordResetOTP.query.filter_by(
        user_id=user.id
    ).first()

    if pending:
        if (now - pending.created_at).total_seconds() < 60:
            return jsonify({
                "error": "Please wait before requesting another OTP."
            }), 429

        db.session.delete(pending)
        db.session.flush()

    otp = str(secrets.randbelow(900000) + 100000)

    reset_otp = models.PasswordResetOTP(
        user_id=user.id,
        otp_hash=generate_password_hash(otp),
        expires_at=now + timedelta(minutes=5),
        attempts=0
    )

    try:
        db.session.add(reset_otp)
        db.session.commit()

        msg = Message(
            subject="Expense Tracker - Password Reset OTP",
            recipients=[user.email],
            body=f"Your password reset OTP is {otp}. It is valid for 5 minutes."
        )

        mail.send(msg)

        return jsonify({
            "message": "If the account exists, a reset OTP will be sent."
        }), 200

    except Exception:
        db.session.rollback()
        app.logger.exception("Password reset OTP failed")
        return jsonify({
            "error": "Could not process request. Please try again."
        }), 500


@app.route("/auth/verify-reset-otp", methods=["POST"])
def verify_reset_otp():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid data"}), 400

    email = data.get("email")
    otp = data.get("otp")

    if not isinstance(email, str) or not isinstance(otp, str):
        return jsonify({"error": "Email and OTP are required"}), 400

    email = email.strip().lower()
    otp = otp.strip()

    if len(otp) != 6 or not otp.isdigit():
        return jsonify({"error": "Invalid OTP"}), 400

    user = models.User.query.filter_by(email=email).first()

    if not user:
        return jsonify({"error": "Invalid or expired OTP"}), 400

    pending = models.PasswordResetOTP.query.filter_by(
        user_id=user.id
    ).first()

    if not pending:
        return jsonify({"error": "Invalid or expired OTP"}), 400

    now = datetime.now(timezone.utc)

    if pending.expires_at <= now:
        db.session.delete(pending)
        db.session.commit()
        return jsonify({"error": "OTP expired. Request a new one."}), 400

    if pending.attempts >= 5:
        db.session.delete(pending)
        db.session.commit()
        return jsonify({"error": "Too many attempts. Request a new OTP."}), 429

    if pending.reset_token_hash is not None:
        return jsonify({"error": "OTP already verified. Continue password reset."}), 400

    if not check_password_hash(pending.otp_hash, otp):
        pending.attempts += 1

        if pending.attempts >= 5:
            db.session.delete(pending)

        db.session.commit()
        return jsonify({"error": "Incorrect OTP"}), 400

    reset_token = secrets.token_urlsafe(32)

    pending.reset_token_hash = generate_password_hash(reset_token)
    pending.reset_token_expires_at = now + timedelta(minutes=10)

    db.session.commit()

    return jsonify({
        "message": "OTP verified successfully!",
        "reset_token": reset_token
    }), 200


@app.route("/auth/reset-password", methods=["POST"])
def reset_password():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid data"}), 400

    email = data.get("email")
    reset_token = data.get("reset_token")
    new_password = data.get("new_password")

    if not all(isinstance(value, str) for value in [email, reset_token, new_password]):
        return jsonify({"error": "All fields are required"}), 400

    email = email.strip().lower()

    if len(new_password) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400

    user = models.User.query.filter_by(email=email).first()

    if not user:
        return jsonify({"error": "Invalid or expired reset token"}), 400

    pending = models.PasswordResetOTP.query.filter_by(
        user_id=user.id
    ).first()

    if not pending or not pending.reset_token_hash:
        return jsonify({"error": "Invalid or expired reset token"}), 400

    now = datetime.now(timezone.utc)

    if (
        not pending.reset_token_expires_at
        or pending.reset_token_expires_at <= now
    ):
        db.session.delete(pending)
        db.session.commit()
        return jsonify({"error": "Reset token expired. Request a new OTP."}), 400

    if not check_password_hash(pending.reset_token_hash, reset_token):
        return jsonify({"error": "Invalid reset token"}), 400

    user.password_hash = generate_password_hash(new_password)

    db.session.delete(pending)
    db.session.commit()

    return jsonify({"message": "Password reset successfully!"}), 200


@app.route("/auth/login", methods=["POST"])
def login():
    data = request.get_json()

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON data"}), 400

    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    user = models.User.query.filter_by(email=email).first()

    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({"error": "Invalid email or password"}), 401

    session.clear()
    session["user_id"] = user.id
    session.permanent = False

    return jsonify({
        "message": "Login successful!",
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email
        }
    }), 200


@app.route("/")
def home():
    return jsonify({
        "message": "Expense Tracker API is running!",
        "database": "Configuration loaded"
    })


@app.route("/db-test")
def db_test():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "Database connected"})

    except Exception:
        app.logger.exception("Database connection test failed")
        return jsonify({"error": "Database connection failed"}), 500


@app.route("/transactions", methods=["POST"])
@login_required
def add_transaction():
    data = request.get_json()

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON data"}), 400

    required_fields = ["amount", "category", "type"]

    if not all(key in data for key in required_fields):
        return jsonify({"error": "Missing required fields"}), 400

    try:
        amount = float(data["amount"])
    except (ValueError, TypeError):
        return jsonify({"error": "Amount must be a valid number"}), 400

    if not math.isfinite(amount) or amount <= 0:
        return jsonify({"error": "Amount must be greater than zero"}), 400

    category = data["category"]
    transaction_type = data["type"]

    if transaction_type not in ["income", "expense"]:
        return jsonify({"error": "Invalid transaction type"}), 400

    if not isinstance(category, str) or not category.strip():
        return jsonify({"error": "Category cannot be empty"}), 400

    if transaction_type == "expense":
        allowed_categories = [
            "Food", "Travel", "Shopping", "Bills", "Other"
        ]
    else:
        allowed_categories = [
            "Salary", "Pocket Money", "Gift", "Other Income"
        ]

    if category.strip() not in allowed_categories:
        return jsonify({
            "error": "Invalid category for this transaction type"
        }), 400

    description = data.get("description", "")

    if not isinstance(description, str):
        return jsonify({"error": "Description must be text"}), 400

    if len(description) > 255:
        return jsonify({
            "error": "Description cannot exceed 255 characters"
        }), 400

    try:
        new_transaction = models.Transaction(
            user_id=session["user_id"],
            amount=amount,
            category=category.strip(),
            description=description.strip(),
            type=transaction_type
        )

        db.session.add(new_transaction)
        db.session.commit()

        return jsonify({
            "message": "Transaction added successfully!",
            "id": new_transaction.id
        }), 201

    except Exception:
        db.session.rollback()
        app.logger.exception("Transaction save failed")
        return jsonify({"error": "Could not save transaction"}), 500


@app.route("/auth/logout", methods=["POST"])
@login_required
def logout():
    session.clear()

    return jsonify({
        "message": "Logged out successfully!"
    }), 200


@app.route("/auth/me", methods=["GET"])
def current_user():
    user_id = session.get("user_id")

    if not user_id:
        return jsonify({"error": "Not logged in"}), 401

    user = db.session.get(models.User, user_id)

    if not user:
        session.clear()
        return jsonify({"error": "User not found"}), 401

    return jsonify({
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email
        }
    }), 200


@app.route("/budget", methods=["GET"])
@login_required
def get_budget():
    user_id = session.get("user_id")
    user = db.session.get(models.User, user_id)

    return jsonify({
        "monthly_budget": user.monthly_budget
    }), 200


@app.route("/budget", methods=["POST"])
@login_required
def set_budget():
    user_id = session.get("user_id")
    user = db.session.get(models.User, user_id)

    if user.monthly_budget is not None:
        return jsonify({
            "error": "Monthly budget can only be set once."
        }), 409

    data = request.get_json()

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid data"}), 400

    budget = data.get("monthly_budget")

    try:
        budget = float(budget)
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid budget amount"}), 400

    if not math.isfinite(budget) or budget <= 0:
        return jsonify({"error": "Budget must be greater than zero"}), 400

    user.monthly_budget = budget
    db.session.commit()

    return jsonify({
        "message": "Budget saved successfully!",
        "monthly_budget": user.monthly_budget
    }), 200


@app.route("/transactions", methods=["GET"])
@login_required
def get_transactions():
    user_id = session["user_id"]

    transactions = models.Transaction.query.filter_by(
        user_id=user_id
    ).order_by(
        models.Transaction.id.desc()
    ).all()

    return jsonify([
        {
            "id": t.id,
            "amount": t.amount,
            "category": t.category,
            "description": t.description,
            "type": t.type,
            "date": t.date.isoformat() if t.date else None
        }
        for t in transactions
    ])



@app.route("/transactions/<int:transaction_id>", methods=["PUT"])
@login_required
def update_transaction(transaction_id):
    transaction = models.Transaction.query.filter_by(
        id=transaction_id,
        user_id=session["user_id"]
    ).first_or_404()

    data = request.get_json()

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON data"}), 400

    # Amount, type and date cannot be changed.
    if any(field in data for field in ["amount", "type", "date"]):
        return jsonify({
            "error": "Amount, type and date cannot be changed."
        }), 400

    if "category" in data:
        category = data["category"]

        if not isinstance(category, str) or not category.strip():
            return jsonify({"error": "Category cannot be empty"}), 400

        if transaction.type == "expense":
            allowed_categories = [
                "Food", "Travel", "Shopping", "Bills", "Other"
            ]
        else:
            allowed_categories = [
                "Salary", "Pocket Money", "Gift", "Other Income"
            ]

        if category.strip() not in allowed_categories:
            return jsonify({
                "error": "This category is not allowed."
            }), 400

        transaction.category = category.strip()

    if "description" in data:
        description = data["description"]

        if not isinstance(description, str):
            return jsonify({"error": "Description must be text"}), 400

        if len(description) > 255:
            return jsonify({
                "error": "Description cannot exceed 255 characters"
            }), 400

        transaction.description = description.strip()

    try:
        db.session.commit()

        return jsonify({
            "message": "Transaction updated successfully!"
        }), 200

    except Exception:
        db.session.rollback()
        app.logger.exception("Transaction update failed")
        return jsonify({"error": "Could not update transaction"}), 500


@app.route("/transactions/<int:transaction_id>", methods=["DELETE"])
@login_required
def delete_transaction(transaction_id):
    user_id = session["user_id"]

    transaction = models.Transaction.query.filter_by(
        id=transaction_id,
        user_id=user_id
    ).first_or_404()

    db.session.delete(transaction)
    db.session.commit()

    return jsonify({
        "message": "Transaction deleted successfully!"
    })


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1")
