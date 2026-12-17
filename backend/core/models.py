"""Validated API contracts and user response fields."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=30, pattern=r"^[A-Za-z0-9_]+$")
    password: str = Field(min_length=8, max_length=72)


class Registration(Credentials):
    nickname: str = Field(min_length=1, max_length=24)

    @field_validator("nickname")
    @classmethod
    def nickname_not_blank(cls, value):
        if not value.strip():
            raise ValueError("昵称不能为空")
        return value.strip()


class PasswordChange(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=72)


class ModMarkerInput(BaseModel):
    second: int = Field(ge=0, le=86400)
    mod_slug: str = Field(min_length=1, max_length=80)
    label: str = Field(default="", max_length=40)
    box: list[float] | None = None

    @field_validator("box")
    @classmethod
    def valid_box(cls, value):
        if value is None or value == []:
            return None
        if len(value) != 4:
            raise ValueError("画面框选坐标须为 [x1, y1, x2, y2]")
        try:
            coords = [round(float(v), 4) for v in value]
        except (TypeError, ValueError) as exc:
            raise ValueError("画面框选坐标须为有效数字") from exc
        x1, y1, x2, y2 = coords
        if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
            raise ValueError("画面框选坐标须为 [x1, y1, x2, y2] 且范围在 0~1")
        return coords


class PostInput(BaseModel):
    title: str = Field(default="", max_length=80, pattern=r"^[^\r\n]*$")
    attach_pack: bool = False
    pack_commit_id: int | None = Field(default=None, gt=0)
    mod_slug: str = Field(default="", max_length=80)
    effect_second: int = Field(default=0, ge=0, le=86400)
    mod_markers: list[ModMarkerInput] = Field(default_factory=list, max_length=12)
    content: str = Field(default="", max_length=3000)
    tags: list[str] = Field(default_factory=list, max_length=5)
    media_ids: list[int] = Field(default_factory=list, max_length=9)
    visibility: Literal["public", "friends", "private"] = "public"

    @field_validator("tags")
    @classmethod
    def valid_tags(cls, values):
        tags = list(dict.fromkeys(x.strip().lstrip("#").strip() for x in values))
        if any(not x or len(x) > 20 for x in tags):
            raise ValueError("每个标签须为 1 至 20 个字符")
        return tags


class CommentInput(BaseModel):
    content: str = Field(min_length=1, max_length=500)
    parent_id: int | None = None


class RatingInput(BaseModel):
    score: int = Field(ge=1, le=5, strict=True)


class FriendInput(BaseModel):
    user_id: int


class FriendDecision(BaseModel):
    action: Literal["accept", "reject"]


class ToggleInput(BaseModel):
    enabled: bool


class WordInput(BaseModel):
    word: str = Field(min_length=1, max_length=30)


def public_user(user):
    """Expose the same account fields in registration, session and admin responses."""
    return {
        key: user[key]
        for key in (
            "id",
            "username",
            "nickname",
            "role",
            "disabled",
            "created_at",
            "last_active",
        )
    }
