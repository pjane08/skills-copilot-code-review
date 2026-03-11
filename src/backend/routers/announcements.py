"""Announcement endpoints for the High School Management System API."""

from datetime import date
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from ..database import announcements_collection, teachers_collection

router = APIRouter(
    prefix="/announcements",
    tags=["announcements"]
)


class AnnouncementPayload(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    message: str = Field(..., min_length=1, max_length=500)
    expiration_date: str
    start_date: Optional[str] = None

    @field_validator("title", "message", mode="before")
    @classmethod
    def strip_text(cls, value: str) -> str:
        if not isinstance(value, str):
            raise ValueError("Invalid text value")
        cleaned_value = value.strip()
        if not cleaned_value:
            raise ValueError("Text fields cannot be empty")
        return cleaned_value

    @field_validator("expiration_date", "start_date", mode="before")
    @classmethod
    def normalize_date(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned_value = value.strip()
        if not cleaned_value:
            return None
        parsed_date = date.fromisoformat(cleaned_value)
        return parsed_date.isoformat()

    @field_validator("expiration_date")
    @classmethod
    def expiration_is_required(cls, value: str) -> str:
        if not value:
            raise ValueError("Expiration date is required")
        return value

    @field_validator("start_date")
    @classmethod
    def start_date_before_expiration(cls, value: Optional[str], info) -> Optional[str]:
        expiration_date = info.data.get("expiration_date")
        if value and expiration_date and value > expiration_date:
            raise ValueError("Start date must be on or before expiration date")
        return value


def require_teacher(username: Optional[str]) -> Dict[str, Any]:
    """Validate that the request comes from an authenticated teacher user."""
    if not username:
        raise HTTPException(status_code=401, detail="Authentication required for this action")

    teacher = teachers_collection.find_one({"_id": username})
    if not teacher:
        raise HTTPException(status_code=401, detail="Invalid teacher credentials")

    return teacher


def serialize_announcement(document: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": document["_id"],
        "title": document["title"],
        "message": document["message"],
        "start_date": document.get("start_date"),
        "expiration_date": document["expiration_date"],
    }


def build_announcement_id(title: str) -> str:
    slug = "-".join(title.lower().split())
    return "".join(character for character in slug if character.isalnum() or character == "-")


@router.get("", response_model=List[Dict[str, Any]])
@router.get("/", response_model=List[Dict[str, Any]])
def get_active_announcements() -> List[Dict[str, Any]]:
    """Get announcements that should currently be shown on the public site."""
    today = date.today().isoformat()
    query = {
        "$and": [
            {"expiration_date": {"$gte": today}},
            {
                "$or": [
                    {"start_date": None},
                    {"start_date": {"$exists": False}},
                    {"start_date": {"$lte": today}},
                ]
            },
        ]
    }
    announcements = announcements_collection.find(query).sort("expiration_date", 1)
    return [serialize_announcement(document) for document in announcements]


@router.get("/manage", response_model=List[Dict[str, Any]])
def get_all_announcements(teacher_username: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    """Get all announcements for management views."""
    require_teacher(teacher_username)
    announcements = announcements_collection.find().sort("expiration_date", 1)
    return [serialize_announcement(document) for document in announcements]


@router.post("", response_model=Dict[str, Any])
@router.post("/", response_model=Dict[str, Any])
def create_announcement(payload: AnnouncementPayload, teacher_username: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Create a new announcement."""
    require_teacher(teacher_username)
    announcement_id = build_announcement_id(payload.title)

    if announcements_collection.find_one({"_id": announcement_id}):
        raise HTTPException(status_code=409, detail="An announcement with this title already exists")

    announcement_document = {
        "_id": announcement_id,
        "title": payload.title,
        "message": payload.message,
        "start_date": payload.start_date,
        "expiration_date": payload.expiration_date,
    }
    announcements_collection.insert_one(announcement_document)
    return serialize_announcement(announcement_document)


@router.put("/{announcement_id}", response_model=Dict[str, Any])
def update_announcement(
    announcement_id: str,
    payload: AnnouncementPayload,
    teacher_username: Optional[str] = Query(None),
) -> Dict[str, Any]:
    """Update an existing announcement."""
    require_teacher(teacher_username)
    existing_announcement = announcements_collection.find_one({"_id": announcement_id})
    if not existing_announcement:
        raise HTTPException(status_code=404, detail="Announcement not found")

    announcements_collection.update_one(
        {"_id": announcement_id},
        {
            "$set": {
                "title": payload.title,
                "message": payload.message,
                "start_date": payload.start_date,
                "expiration_date": payload.expiration_date,
            }
        },
    )

    updated_announcement = announcements_collection.find_one({"_id": announcement_id})
    return serialize_announcement(updated_announcement)


@router.delete("/{announcement_id}", response_model=Dict[str, str])
def delete_announcement(announcement_id: str, teacher_username: Optional[str] = Query(None)) -> Dict[str, str]:
    """Delete an announcement."""
    require_teacher(teacher_username)
    result = announcements_collection.delete_one({"_id": announcement_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Announcement not found")
    return {"message": "Announcement deleted"}