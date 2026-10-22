from datetime import date, datetime, timezone
from enum import Enum

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Role(str, Enum):
    passenger = "passenger"
    admin = "admin"


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    email: str = Field(index=True, unique=True, max_length=254)
    full_name: str = Field(max_length=120)
    hashed_password: str
    role: Role = Field(default=Role.passenger)
    is_active: bool = True
    created_at: datetime = Field(default_factory=utcnow)


class Station(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    code: str = Field(index=True, unique=True, max_length=10)
    name: str = Field(index=True, max_length=120)
    city: str = Field(index=True, max_length=120)


class Train(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    number: str = Field(index=True, unique=True, max_length=20)
    name: str = Field(max_length=120)
    source_station_id: int = Field(foreign_key="station.id", index=True)
    destination_station_id: int = Field(foreign_key="station.id", index=True)
    departure_time: str = Field(max_length=5, description="24-hour HH:MM")
    arrival_time: str = Field(max_length=5, description="24-hour HH:MM")
    total_seats: int = Field(gt=0)
    fare: float = Field(ge=0)
    travel_date: date | None = Field(default=None, index=True)
    is_active: bool = True


class BookingStatus(str, Enum):
    confirmed = "confirmed"
    cancelled = "cancelled"


class Booking(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("pnr", name="uq_booking_pnr"),)
    id: int | None = Field(default=None, primary_key=True)
    pnr: str = Field(index=True, max_length=12)
    user_id: int = Field(foreign_key="user.id", index=True)
    train_id: int = Field(foreign_key="train.id", index=True)
    passenger_name: str = Field(max_length=120)
    passenger_age: int = Field(ge=1, le=120)
    seats: int = Field(gt=0)
    total_fare: float = Field(ge=0)
    status: BookingStatus = Field(default=BookingStatus.confirmed)
    created_at: datetime = Field(default_factory=utcnow)
    cancelled_at: datetime | None = None
