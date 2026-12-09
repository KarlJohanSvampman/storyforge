"""Database-backed abuse controls for public review actions."""
from datetime import datetime, timedelta, timezone
import uuid
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from .models import ReviewAbuseEvent, User

REVIEW_ACTION_LIMITS = {"review_submit": 5, "review_report": 10}
REVIEW_ACTION_WINDOW = timedelta(hours=1)

def record_review_action(db: Session, user_id: uuid.UUID, action: str) -> None:
    """Reserve one action in a rolling hour, serialized on the account row."""
    limit = REVIEW_ACTION_LIMITS.get(action)
    if limit is None:
        raise ValueError("Unsupported review action: " + action)
    account = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if account is None:
        raise HTTPException(status_code=401, detail="Authenticated account not found.")
    cutoff = datetime.now(timezone.utc) - REVIEW_ACTION_WINDOW
    count = db.scalar(select(func.count(ReviewAbuseEvent.id)).where(
        ReviewAbuseEvent.user_id == user_id,
        ReviewAbuseEvent.action == action,
        ReviewAbuseEvent.created_at >= cutoff,
    )) or 0
    if count >= limit:
        raise HTTPException(status_code=429,
            detail="Too many review actions. Please try again later.",
            headers={"Retry-After": "3600"})
    db.add(ReviewAbuseEvent(user_id=user_id, action=action))
    db.flush()
