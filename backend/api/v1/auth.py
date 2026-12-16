import secrets
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, get_db, require_role
from backend.audit.service import get_audit_logs, log_audit_event
from backend.auth.service import (
    DEMO_PERSONAS,
    authenticate_user,
    create_user,
    ensure_demo_user_and_permissions,
    get_user_by_email,
    get_user_by_id,
    seed_default_users,
)
from backend.core.config import settings
from backend.core.exceptions import AuthenticationError, AuthorizationError, Patient360Exception
from backend.core.security import create_access_token, create_refresh_token, decode_token
from backend.models.user import User
from backend.schemas.audit import AuditLogResponse
from backend.schemas.auth import (
    DemoLoginRequest,
    DemoRoleItem,
    DemoRolesResponse,
    LoginRequest,
    OtpRequest,
    OtpResponse,
    OtpVerifyRequest,
    RoleEnum,
    TokenRefreshRequest,
    TokenResponse,
    UserCreate,
    UserResponse,
)

router = APIRouter()

# In-memory OTP registry and rate-limit tracker for verification sessions
OTP_REGISTRY: dict[str, dict] = {}
OTP_RATE_LIMITS: dict[str, list[float]] = {}
OTP_TTL_SECONDS = 600.0
OTP_MAX_ATTEMPTS = 5
OTP_RATE_LIMIT_WINDOW_SECONDS = 300.0
OTP_RATE_LIMIT_MAX_REQUESTS = 5
PUBLIC_REGISTRATION_ROLES: frozenset[RoleEnum] = frozenset(
    {RoleEnum.REVIEWER, RoleEnum.RESEARCHER, RoleEnum.PATIENT}
)


def _should_expose_dev_otp() -> bool:
    """Return True only in explicit local development or test configurations, never in production."""
    if settings.is_production:
        return False
    if settings.EXPOSE_DEV_OTP:
        return True
    if settings.is_testing:
        return True
    return settings.ENVIRONMENT == "development" and settings.DEBUG and settings.DEMO_MODE


def _ensure_otp_available() -> None:
    """Disable OTP endpoints in production until an email delivery provider is configured."""
    if settings.is_production:
        raise Patient360Exception(
            message=(
                "Email OTP authentication is unavailable in production because no email delivery "
                "provider is configured. Please sign in with your institutional password."
            ),
            code="OTP_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


@router.post("/otp/request", response_model=OtpResponse)
def request_otp(
    otp_in: OtpRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> OtpResponse:
    """
    Dispatches a 6-digit one-time verification code (OTP) to the specified clinical email.
    Supports seamless login and non-privileged registration for healthcare clinicians and researchers.
    """
    _ensure_otp_available()
    if otp_in.role not in PUBLIC_REGISTRATION_ROLES:
        raise AuthorizationError(
            "Public registration is restricted to approved non-privileged roles "
            "(reviewer, researcher, patient). Privileged accounts require administrator provisioning."
        )

    email = otp_in.email.lower().strip()
    ip_addr = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "unknown")

    now = time.time()
    window_start = now - OTP_RATE_LIMIT_WINDOW_SECONDS
    recent_requests = [ts for ts in OTP_RATE_LIMITS.get(email, []) if ts > window_start]
    if len(recent_requests) >= OTP_RATE_LIMIT_MAX_REQUESTS:
        OTP_RATE_LIMITS[email] = recent_requests
        log_audit_event(
            db,
            action="OTP_RATE_LIMITED",
            resource_type="auth",
            ip_address=ip_addr,
            user_agent=user_agent,
            status="DENIED",
            details={"email": email},
        )
        raise Patient360Exception(
            message="Too many verification code requests. Please wait before requesting another code.",
            code="RATE_LIMITED",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )
    recent_requests.append(now)
    OTP_RATE_LIMITS[email] = recent_requests

    code = f"{secrets.randbelow(900000) + 100000}"
    expires_at = now + OTP_TTL_SECONDS

    OTP_REGISTRY[email] = {
        "code": code,
        "expires_at": expires_at,
        "attempts": 0,
        "full_name": otp_in.full_name,
        "role": otp_in.role,
    }

    log_audit_event(
        db,
        action="OTP_REQUESTED",
        resource_type="auth",
        ip_address=ip_addr,
        user_agent=user_agent,
        status="SUCCESS",
        details={"email": email},
    )

    return OtpResponse(
        status="success",
        message="A 6-digit verification code has been dispatched to your email address.",
        email=email,
        dev_otp=code if _should_expose_dev_otp() else None,
    )


@router.post("/otp/verify", response_model=TokenResponse)
def verify_otp(
    verify_in: OtpVerifyRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    """
    Verifies the 6-digit OTP code, provisions non-privileged user accounts if not present,
    and returns JWT access and refresh tokens.
    """
    _ensure_otp_available()
    email = verify_in.email.lower().strip()
    session = OTP_REGISTRY.get(email)

    if not session:
        raise AuthenticationError("No verification session found for this email. Please request a new code.")

    if time.time() > session["expires_at"]:
        OTP_REGISTRY.pop(email, None)
        raise AuthenticationError("The verification code has expired. Please request a new code.")

    if session["attempts"] >= OTP_MAX_ATTEMPTS:
        OTP_REGISTRY.pop(email, None)
        raise AuthenticationError("Maximum verification attempts exceeded. Please request a new code.")

    if not secrets.compare_digest(verify_in.otp.strip(), str(session["code"])):
        session["attempts"] += 1
        if session["attempts"] >= OTP_MAX_ATTEMPTS:
            OTP_REGISTRY.pop(email, None)
            raise AuthenticationError("Maximum verification attempts exceeded. Please request a new code.")
        raise AuthenticationError("Invalid verification code. Please check your email and try again.")

    # Code verified successfully! Consume session immediately to prevent reuse
    OTP_REGISTRY.pop(email, None)

    # Locate user or auto-register non-privileged user
    user = get_user_by_email(db, email=email)
    if not user:
        requested_role = verify_in.role or session.get("role") or RoleEnum.REVIEWER
        if requested_role not in PUBLIC_REGISTRATION_ROLES:
            raise AuthorizationError(
                "Public registration is restricted to approved non-privileged roles "
                "(reviewer, researcher, patient). Privileged accounts require administrator provisioning."
            )
        full_name = (
            verify_in.full_name
            or session.get("full_name")
            or email.split("@")[0].replace(".", " ").replace("_", " ").title()
        )
        rand_secret = secrets.token_urlsafe(24)
        user = create_user(
            db,
            user_in=UserCreate(
                email=email,
                full_name=full_name,
                role=requested_role,
                password=rand_secret,
            ),
        )

    if not user.is_active:
        raise AuthenticationError("This clinical account is deactivated. Contact hospital administration.")

    ip_addr = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "unknown")

    access_token = create_access_token(subject=user.id, role=user.role)
    refresh_token = create_refresh_token(subject=user.id, role=user.role)

    log_audit_event(
        db,
        action="LOGIN_OTP_SUCCESS",
        resource_type="auth",
        user_id=user.id,
        ip_address=ip_addr,
        user_agent=user_agent,
        status="SUCCESS",
        details={"email": user.email, "role": user.role},
    )

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
def login(
    login_in: LoginRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    """
    Authenticates user credentials and issues JWT access and refresh tokens.
    Records audit log entries for both successful and failed attempts.
    """
    ip_addr = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "unknown")

    try:
        user = authenticate_user(db, email=login_in.email, password=login_in.password)
    except AuthenticationError as exc:
        log_audit_event(
            db,
            action="LOGIN_ATTEMPT",
            resource_type="auth",
            ip_address=ip_addr,
            user_agent=user_agent,
            status="FAILURE",
            details={"email": login_in.email, "reason": str(exc)},
        )
        raise

    access_token = create_access_token(subject=user.id, role=user.role)
    refresh_token = create_refresh_token(subject=user.id, role=user.role)

    log_audit_event(
        db,
        action="LOGIN_SUCCESS",
        resource_type="auth",
        user_id=user.id,
        ip_address=ip_addr,
        user_agent=user_agent,
        status="SUCCESS",
        details={"email": user.email, "role": user.role},
    )

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_token(
    refresh_in: TokenRefreshRequest,
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    """Issues a fresh access token using a valid JWT refresh token."""
    payload = decode_token(refresh_in.refresh_token, expected_type="refresh")
    user_id = payload.get("sub")
    if not user_id:
        raise AuthenticationError("Invalid refresh token payload.")

    user = get_user_by_id(db, user_id=user_id)
    if not user or not user.is_active:
        raise AuthenticationError("User is no longer active.")

    new_access_token = create_access_token(subject=user.id, role=user.role)

    return TokenResponse(
        access_token=new_access_token,
        refresh_token=refresh_in.refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserResponse)
def get_current_user_profile(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    """Returns the profile of the currently authenticated user."""
    return UserResponse.model_validate(current_user)


@router.get("/users", response_model=list[UserResponse])
def list_users(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_role("admin"))],
) -> list[UserResponse]:
    """Admin-only endpoint listing all platform users."""
    users = db.query(User).all()
    return [UserResponse.model_validate(u) for u in users]


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def admin_create_user(
    user_in: UserCreate,
    db: Annotated[Session, Depends(get_db)],
    admin_user: Annotated[User, Depends(require_role("admin"))],
) -> UserResponse:
    """Admin-only endpoint to provision a new user account."""
    new_user = create_user(db, user_in=user_in)
    log_audit_event(
        db,
        action="USER_PROVISIONED",
        resource_type="users",
        user_id=admin_user.id,
        resource_id=new_user.id,
        status="SUCCESS",
        details={"created_email": new_user.email, "assigned_role": new_user.role},
    )
    return UserResponse.model_validate(new_user)


@router.post("/seed-demo-users", response_model=list[UserResponse])
def seed_demo_accounts(
    db: Annotated[Session, Depends(get_db)],
) -> list[UserResponse]:
    """
    Development/testing-only endpoint to seed synthetic demo persona accounts.
    Disabled in production or when DEMO_MODE is false.
    """
    if settings.is_production or not settings.DEMO_MODE:
        raise AuthorizationError("Demo user seeding is disabled on this server.")
    seeded = seed_default_users(db)
    return [UserResponse.model_validate(u) for u in seeded.values()]


@router.get("/demo-roles", response_model=DemoRolesResponse)
def get_demo_roles() -> DemoRolesResponse:
    """
    Returns the list of available one-click demo personas and demo mode status.
    If demo mode is disabled or running in production, returns an empty role list.
    """
    if settings.is_production or not settings.DEMO_MODE:
        return DemoRolesResponse(demo_mode=False, roles=[])

    roles_list = [
        DemoRoleItem(
            key=k,
            name=v["full_name"],
            title=v["title"],
            email=v["email"],
            role=v["role"],
            department=v["department"],
            description=v["description"],
            avatar_initials=v["avatar_initials"],
        )
        for k, v in DEMO_PERSONAS.items()
    ]
    return DemoRolesResponse(demo_mode=True, roles=roles_list)


@router.post("/demo-login", response_model=TokenResponse)
def demo_login(
    demo_in: DemoLoginRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    """
    One-click demonstration authentication endpoint.
    Instantly provisions/retrieves the designated demo user role,
    configures their patient permissions, and returns real signed JWT session tokens.
    """
    if settings.is_production or not settings.DEMO_MODE:
        raise AuthorizationError("One-click demo mode is disabled on this server.")

    user = ensure_demo_user_and_permissions(db, role_key=demo_in.role_key)

    ip_addr = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "unknown")

    access_token = create_access_token(subject=user.id, role=user.role)
    refresh_token = create_refresh_token(subject=user.id, role=user.role)

    log_audit_event(
        db,
        action="DEMO_LOGIN_SUCCESS",
        resource_type="auth",
        user_id=user.id,
        ip_address=ip_addr,
        user_agent=user_agent,
        status="SUCCESS",
        details={"role_key": demo_in.role_key, "email": user.email, "role": user.role},
    )

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user),
    )


@router.get("/audit-logs", response_model=list[AuditLogResponse])
def list_audit_logs(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(["admin", "hospital_admin"]))],
    limit: int = 50,
    offset: int = 0,
    action: str | None = None,
) -> list[AuditLogResponse]:
    """
    Retrieve paginated immutable audit logs.
    Restricted to system administrators and hospital administrators.
    """
    logs = get_audit_logs(db, limit=min(limit, 200), offset=offset, action=action)
    return [AuditLogResponse.model_validate(log) for log in logs]


