from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class CreateUserRequest(BaseModel):
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=12)]
    role: Literal["admin", "staff"] = "staff"


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    role: str


class AttachmentResponse(BaseModel):
    id: str
    name: str
    content_type: str
    size_bytes: int


class MessageResponse(BaseModel):
    id: str
    sender: str
    subject: str
    snippet: str
    received_at: str
    category: str
    unread: bool
    has_attachments: bool
    attachments: list[AttachmentResponse] = Field(default_factory=list)


class InboxResponse(BaseModel):
    connected: bool
    email: str | None = None
    messages: list[MessageResponse] = Field(default_factory=list)


class DocumentResponse(BaseModel):
    id: int
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    created_at: datetime