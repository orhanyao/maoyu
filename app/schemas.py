from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InputModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')


class CatInput(InputModel):
    name: str = Field(min_length=1, max_length=60)
    sex: Literal['unknown', 'male', 'female'] = 'unknown'
    color: str = Field(default='', max_length=60)
    community: str = Field(default='未分组', min_length=1, max_length=80)
    description: str = Field(default='', max_length=2000)
    neutered: bool = False
    vaccinated: bool = False
    health: Literal['healthy', 'observe', 'urgent'] = 'healthy'
    adoption_status: Literal['available', 'unavailable', 'adopted'] = 'unavailable'


class CatPatch(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    sex: Literal['unknown', 'male', 'female'] | None = None
    color: str | None = Field(default=None, max_length=60)
    community: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    neutered: bool | None = None
    vaccinated: bool | None = None
    health: Literal['healthy', 'observe', 'urgent'] | None = None
    adoption_status: Literal['available', 'unavailable', 'adopted'] | None = None


class SightingInput(InputModel):
    cat_id: int = Field(gt=0)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    location: str = Field(min_length=1, max_length=120)
    source: Literal['user', 'camera', 'device'] = 'user'
    observed_at: datetime
    notes: str = Field(default='', max_length=2000)
    image_url: str | None = Field(default=None, max_length=100)

    @field_validator('observed_at')
    @classmethod
    def valid_time(cls, value):
        if value.tzinfo is None:
            raise ValueError('目击时间需要时区，例如 2026-12-02T10:00:00+08:00')
        if value > datetime.now(timezone.utc):
            raise ValueError('目击时间不能在未来')
        try:
            return value.astimezone(timezone.utc)
        except (OverflowError, ValueError) as exc:
            raise ValueError('目击时间超出可存储范围') from exc


class CareInput(InputModel):
    kind: Literal['tnr', 'vaccine', 'rescue']
    notes: str = Field(min_length=1, max_length=2000)


class PostInput(InputModel):
    author: str = Field(min_length=1, max_length=60)
    category: Literal['daily', 'rescue', 'science'] = 'daily'
    content: str = Field(min_length=1, max_length=3000)
    cat_id: int | None = Field(default=None, gt=0)


class AdoptionInput(InputModel):
    cat_id: int = Field(gt=0)
    applicant: str = Field(min_length=1, max_length=60)
    contact: str = Field(min_length=1, max_length=120)
    experience: str = Field(default='', max_length=2000)
    home: str = Field(min_length=1, max_length=2000)
    commitment: Literal[True]


class AdoptionReview(InputModel):
    status: Literal['approved', 'rejected']
