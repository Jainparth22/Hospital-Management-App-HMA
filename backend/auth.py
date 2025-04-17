# backend/auth.py
from flask import Blueprint, request, jsonify, current_app
from backend.models import db
from backend.models.user import User
from backend.models.patient import Patient
from flask_jwt_extended import (
    JWTManager, create_access_token, jwt_required, get_jwt_identity, get_jwt
)
from datetime import timedelta

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")
jwt = JWTManager()  # will be initialized in app factory


@auth_bp.route("/register", methods=["POST"])
def register():
    """
    Patient self-registration endpoint.
    Body: { "username": "", "email": "", "password": "", "full_name": "", "contact_number": "" }
    Only role 'patient' can self-register.
    """
    data = request.get_json() or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip().lower() or None
    password = data.get("password") or ""
    full_name = data.get("full_name")
    contact = data.get("contact_number")

    if not username or not password:
        return jsonify({"msg": "username and password required"}), 400

    if len(password) < 8:
        return jsonify({"msg": "password must be at least 8 characters"}), 400

    taken = User.username == username
    if email:  # "email IS NULL" would match every account without one
        taken = taken | (User.email == email)
    if User.query.filter(taken).first():
        return jsonify({"msg": "username or email already exists"}), 409

    user = User(username=username, email=email, role="patient")
    user.set_password(password)
    db.session.add(user)
    db.session.flush()  # one transaction: no user without a patient profile

    patient = Patient(user_id=user.id, full_name=full_name, contact_number=contact)
    db.session.add(patient)
    db.session.commit()

    return jsonify({"msg": "registered", "user": user.to_dict()}), 201


@auth_bp.route("/login", methods=["POST"])
def login():
    """
    Login using username OR email OR patient phone (contact_number).
    Body: { "username": "<username|email|phone>", "password": "<>" }
    """
    data = request.get_json() or {}

    # frontend still sends "username" but we treat it as a generic identifier
    identifier = (data.get("username") or data.get("identifier") or "").strip()
    password = data.get("password") or ""

    if not identifier or not password:
        return jsonify({"msg": "username/email/phone and password required"}), 400

    user = None

    # 1) try username
    user = User.query.filter_by(username=identifier).first()

    # 2) try email
    if not user:
        user = User.query.filter_by(email=identifier).first()

    # 3) try patient phone (contact_number)
    if not user:
        patient = Patient.query.filter_by(contact_number=identifier).first()
        if patient:
            user = patient.user

    # OPTIONAL: if doctors also have contact_number and a relationship to User, you can add similar lookup here.

    if not user or not user.check_password(password):
        return jsonify({"msg": "invalid credentials"}), 401

    if not user.is_active:
        return jsonify({"msg": "account disabled"}), 403

    identity = str(user.id)

    # keep same expiry logic as before
    expires = current_app.config.get("JWT_ACCESS_TOKEN_EXPIRES")
    if expires is None:
        expires = timedelta(hours=1)

    access_token = create_access_token(
        identity=identity,
        additional_claims={"role": user.role},
        expires_delta=expires,
    )

    return jsonify({
        "access_token": access_token,
        "user": user.to_dict(),
        "expires_in_seconds": int(expires.total_seconds())
    }), 200


@auth_bp.route("/me", methods=["GET"])
@jwt_required()
def me():
    """
    Returns current user info (from DB) using token identity and jwt claims
    """
    # identity was stored as string -> convert back to int
    ident = get_jwt_identity()
    try:
        user_id = int(ident)
    except (TypeError, ValueError):
        return jsonify({"msg": "invalid token identity"}), 401

    claims = get_jwt() or {}
    role = claims.get("role")
    user = User.query.get(user_id)
    if not user:
        return jsonify({"msg": "user not found"}), 404

    # you may include role from claims or user.role (DB) — both should match
    resp = user.to_dict()
    resp["role_claim"] = role
    return jsonify({"user": resp}), 200


@auth_bp.route("/change-password", methods=["POST"])
@jwt_required()
def change_password():
    """
    Change password for the currently logged-in user.
    Body: { "old_password": "...", "new_password": "..." }
    """
    ident = get_jwt_identity()
    try:
        user_id = int(ident)
    except (TypeError, ValueError):
        return jsonify({"msg": "invalid token identity"}), 401

    data = request.get_json() or {}
    old_password = data.get("old_password") or ""
    new_password = data.get("new_password") or ""

    if not old_password or not new_password:
        return jsonify({"msg": "old_password and new_password are required"}), 400

    if len(new_password) < 8:
        return jsonify({"msg": "new password must be at least 8 characters"}), 400

    user = User.query.get(user_id)
    if not user:
        return jsonify({"msg": "user not found"}), 404

    if not user.check_password(old_password):
        return jsonify({"msg": "old password is incorrect"}), 400

    user.set_password(new_password)
    db.session.commit()

    return jsonify({"msg": "password updated"}), 200
