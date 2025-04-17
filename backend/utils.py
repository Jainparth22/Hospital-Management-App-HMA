# backend/utils.py
from functools import wraps
from flask import jsonify
from flask_jwt_extended import get_jwt_identity, get_jwt, jwt_required
from backend.models.user import User


def role_required(*allowed_roles):
    """
    JWT-based role guard decorator.

    Usage:
        @role_required('admin')
        @role_required('doctor', 'admin')
        @role_required()           # any authenticated, active user
    """
    def decorator(fn):
        @wraps(fn)
        @jwt_required()
        def wrapper(*args, **kwargs):
            # Identity is stored as a string in the JWT — convert back to int
            ident = get_jwt_identity()
            try:
                user_id = int(ident)
            except (TypeError, ValueError):
                return jsonify({"msg": "invalid token identity"}), 401

            # Always load user from DB to check is_active status
            user = User.query.get(user_id)
            if not user:
                return jsonify({"msg": "user not found"}), 401

            if not user.is_active:
                return jsonify({"msg": "forbidden - user inactive"}), 403

            # If no roles specified, any active authenticated user is allowed
            if not allowed_roles:
                return fn(*args, **kwargs)

            # Prefer role from token claims; fall back to DB role if missing
            claims = get_jwt() or {}
            role = claims.get("role") or getattr(user, "role", None)

            if role not in allowed_roles:
                return jsonify({"msg": "forbidden - insufficient role"}), 403

            return fn(*args, **kwargs)
        return wrapper
    return decorator


def csv_safe(value):
    """Stop spreadsheet programs from running a cell as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text
