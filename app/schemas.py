from datetime import date, datetime
import re
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models import BookingStatus, Role


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=128)


class UserRead(BaseModel):
    id: int
    email: str
    full_name: str
    role: Role
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class StationCreate(BaseModel):
    code: str = Field(min_length=2, max_length=10, pattern=r"^[A-Za-z0-9]+$")
    name: str = Field(min_length=2, max_length=120)
    city: str = Field(min_length=2, max_length=120)


class StationUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=2, max_length=10, pattern=r"^[A-Za-z0-9]+$")
    name: str | None = Field(default=None, min_length=2, max_length=120)
    city: str | None = Field(default=None, min_length=2, max_length=120)


class StationRead(StationCreate):
    id: int
    model_config = ConfigDict(from_attributes=True)


class TrainCreate(BaseModel):
    number: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=2, max_length=120)
    source_station_id: int = Field(gt=0)
    destination_station_id: int = Field(gt=0)
    departure_time: str
    arrival_time: str
    total_seats: int = Field(gt=0, le=1000)
    fare: float = Field(ge=0, le=1_000_000)
    travel_date: date | None = None

    @field_validator("departure_time", "arrival_time")
    @classmethod
    def valid_hhmm(cls, value: str) -> str:
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("time must use 24-hour HH:MM format")
        return value


class TrainUpdate(BaseModel):
    number: str | None = Field(default=None, min_length=1, max_length=20)
    name: str | None = Field(default=None, min_length=2, max_length=120)
    source_station_id: int | None = Field(default=None, gt=0)
    destination_station_id: int | None = Field(default=None, gt=0)
    departure_time: str | None = None
    arrival_time: str | None = None
    total_seats: int | None = Field(default=None, gt=0, le=1000)
    fare: float | None = Field(default=None, ge=0, le=1_000_000)
    travel_date: date | None = None
    is_active: bool | None = None

    @field_validator("departure_time", "arrival_time")
    @classmethod
    def valid_optional_hhmm(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("time must use 24-hour HH:MM format")
        return value


class TrainRead(TrainCreate):
    id: int
    is_active: bool
    model_config = ConfigDict(from_attributes=True)


class TrainSearchResult(TrainRead):
    available_seats: int


class BookingCreate(BaseModel):
    train_id: int = Field(gt=0)
    passenger_name: str = Field(min_length=1, max_length=120)
    passenger_age: int = Field(ge=1, le=120)
    seats: int = Field(gt=0, le=20)


class BookingRead(BaseModel):
    id: int
    pnr: str
    user_id: int
    train_id: int
    passenger_name: str
    passenger_age: int
    seats: int
    total_fare: float
    status: BookingStatus
    created_at: datetime
    cancelled_at: datetime | None

    model_config = ConfigDict(from_attributes=True)
