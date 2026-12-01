import secrets
import string
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Query, status
from sqlalchemy import func
from sqlmodel import Session, select

from app.auth import get_current_user, require_admin
from app.config import get_settings
from app.database import create_db_and_tables, engine, get_session, transaction
from app.models import Booking, BookingStatus, Role, Station, Train, User
from app.schemas import BookingCreate, BookingRead, LoginRequest, StationCreate, StationRead, StationUpdate, Token, TrainCreate, TrainSearchResult, TrainRead, TrainUpdate, UserCreate, UserRead
from app.security import create_access_token, hash_password, verify_password

def initialize_application() -> None:
    create_db_and_tables()
    settings = get_settings()
    if not settings.admin_email or not settings.admin_password:
        return
    with Session(engine) as session:
        existing = session.exec(select(User).where(User.email == settings.admin_email.lower())).first()
        if existing:
            if existing.role != Role.admin:
                raise RuntimeError("Configured admin email belongs to a passenger; choose a new ADMIN_EMAIL")
            return
        user = User(email=settings.admin_email.lower(), full_name="RailConnect Administrator", hashed_password=hash_password(settings.admin_password), role=Role.admin)
        session.add(user)
        session.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_application()
    yield


app = FastAPI(title="RailConnect API", description="College railway reservation backend", version="1.0.0", lifespan=lifespan)


@app.get("/", tags=["system"])
def root() -> dict[str, str]:
    return {"message": "RailConnect API", "docs": "/docs", "health": "/health"}


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/auth/register", response_model=UserRead, status_code=status.HTTP_201_CREATED, tags=["auth"])
def register(data: UserCreate, session: Session = Depends(get_session)) -> User:
    email = str(data.email).lower()
    if session.exec(select(User).where(User.email == email)).first():
        raise HTTPException(status_code=409, detail="Email is already registered")
    user = User(email=email, full_name=data.full_name.strip(), hashed_password=hash_password(data.password), role=Role.passenger)
    session.add(user)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(status_code=409, detail="Email is already registered")
    session.refresh(user)
    return user


@app.post("/auth/token", response_model=Token, tags=["auth"])
def login(data: LoginRequest, session: Session = Depends(get_session)) -> Token:
    user = session.exec(select(User).where(User.email == str(data.email).lower())).first()
    if not user or not user.is_active or not verify_password(data.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Incorrect email or password", headers={"WWW-Authenticate": "Bearer"})
    return Token(access_token=create_access_token(str(user.id)))


@app.get("/auth/me", response_model=UserRead, tags=["auth"])
def me(user: User = Depends(get_current_user)) -> User:
    return user


@app.post("/stations", response_model=StationRead, status_code=201, tags=["stations"])
def create_station(data: StationCreate, _admin: User = Depends(require_admin), session: Session = Depends(get_session)) -> Station:
    station = Station(code=data.code.upper(), name=data.name.strip(), city=data.city.strip())
    session.add(station)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(status_code=409, detail="Station code already exists")
    session.refresh(station)
    return station


@app.get("/stations", response_model=list[StationRead], tags=["stations"])
def list_stations(session: Session = Depends(get_session)) -> list[Station]:
    return list(session.exec(select(Station).order_by(Station.code)).all())


@app.get("/stations/{station_id}", response_model=StationRead, tags=["stations"])
def get_station(station_id: int, session: Session = Depends(get_session)) -> Station:
    station = session.get(Station, station_id)
    if not station:
        raise HTTPException(status_code=404, detail="Station not found")
    return station


@app.patch("/stations/{station_id}", response_model=StationRead, tags=["stations"])
def update_station(station_id: int, data: StationUpdate, _admin: User = Depends(require_admin), session: Session = Depends(get_session)) -> Station:
    station = session.get(Station, station_id)
    if not station:
        raise HTTPException(status_code=404, detail="Station not found")
    changes = data.model_dump(exclude_unset=True)
    if "code" in changes:
        changes["code"] = changes["code"].upper()
    for key, value in changes.items():
        setattr(station, key, value.strip() if isinstance(value, str) else value)
    session.add(station)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(status_code=409, detail="Station code already exists")
    session.refresh(station)
    return station


@app.delete("/stations/{station_id}", status_code=204, tags=["stations"])
def delete_station(station_id: int, _admin: User = Depends(require_admin), session: Session = Depends(get_session)) -> None:
    station = session.get(Station, station_id)
    if not station:
        raise HTTPException(status_code=404, detail="Station not found")
    used = session.exec(select(Train.id).where((Train.source_station_id == station_id) | (Train.destination_station_id == station_id))).first()
    if used:
        raise HTTPException(status_code=409, detail="Station is used by a train; update or remove the train first")
    session.delete(station)
    session.commit()


@app.post("/trains", response_model=TrainRead, status_code=201, tags=["trains"])
def create_train(data: TrainCreate, _admin: User = Depends(require_admin), session: Session = Depends(get_session)) -> Train:
    if data.source_station_id == data.destination_station_id:
        raise HTTPException(status_code=422, detail="Source and destination must differ")
    if not session.get(Station, data.source_station_id) or not session.get(Station, data.destination_station_id):
        raise HTTPException(status_code=404, detail="Source or destination station not found")
    train = Train(**data.model_dump())
    session.add(train)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(status_code=409, detail="Train number already exists")
    session.refresh(train)
    return train


@app.get("/trains/search", response_model=list[TrainSearchResult], tags=["trains"])
def search_trains(source: int = Query(gt=0), destination: int = Query(gt=0), travel_date: date | None = None, session: Session = Depends(get_session)) -> list[dict]:
    if source == destination:
        raise HTTPException(status_code=422, detail="Source and destination must differ")
    query = select(Train).where(Train.source_station_id == source, Train.destination_station_id == destination, Train.is_active == True)  # noqa: E712
    if travel_date:
        query = query.where((Train.travel_date == travel_date) | (Train.travel_date.is_(None)))
    trains = session.exec(query.order_by(Train.departure_time)).all()
    results = []
    for train in trains:
        sold = session.exec(select(func.coalesce(func.sum(Booking.seats), 0)).where(Booking.train_id == train.id, Booking.status == BookingStatus.confirmed)).one()
        results.append({**train.model_dump(), "available_seats": max(0, train.total_seats - sold)})
    return results


@app.get("/trains/{train_id}", response_model=TrainRead, tags=["trains"])
def get_train(train_id: int, session: Session = Depends(get_session)) -> Train:
    train = session.get(Train, train_id)
    if not train:
        raise HTTPException(status_code=404, detail="Train not found")
    return train


@app.patch("/trains/{train_id}", response_model=TrainRead, tags=["trains"])
def update_train(train_id: int, data: TrainUpdate, _admin: User = Depends(require_admin), session: Session = Depends(get_session)) -> Train:
    train = session.get(Train, train_id)
    if not train:
        raise HTTPException(status_code=404, detail="Train not found")
    changes = data.model_dump(exclude_unset=True)
    candidate_source = changes.get("source_station_id", train.source_station_id)
    candidate_destination = changes.get("destination_station_id", train.destination_station_id)
    if candidate_source == candidate_destination:
        raise HTTPException(status_code=422, detail="Source and destination must differ")
    for station_id in (changes.get("source_station_id"), changes.get("destination_station_id")):
        if station_id is not None and not session.get(Station, station_id):
            raise HTTPException(status_code=404, detail="Source or destination station not found")
    confirmed_seats = session.exec(select(func.coalesce(func.sum(Booking.seats), 0)).where(Booking.train_id == train.id, Booking.status == BookingStatus.confirmed)).one()
    if "total_seats" in changes and changes["total_seats"] < confirmed_seats:
        raise HTTPException(status_code=409, detail="Total seats cannot be lower than confirmed bookings")
    for key, value in changes.items():
        setattr(train, key, value)
    session.add(train)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(status_code=409, detail="Train number already exists")
    session.refresh(train)
    return train


@app.delete("/trains/{train_id}", status_code=204, tags=["trains"])
def delete_train(train_id: int, _admin: User = Depends(require_admin), session: Session = Depends(get_session)) -> None:
    train = session.get(Train, train_id)
    if not train:
        raise HTTPException(status_code=404, detail="Train not found")
    bookings_exist = session.exec(select(Booking.id).where(Booking.train_id == train.id)).first()
    if bookings_exist:
        raise HTTPException(status_code=409, detail="Train has booking history; deactivate it instead")
    session.delete(train)
    session.commit()




def new_pnr(session: Session) -> str:
    alphabet = string.ascii_uppercase + string.digits
    for _ in range(10):
        pnr = "RC" + "".join(secrets.choice(alphabet) for _ in range(8))
        if not session.exec(select(Booking).where(Booking.pnr == pnr)).first():
            return pnr
    raise HTTPException(status_code=503, detail="Could not allocate a PNR; please retry")


@app.post("/bookings", response_model=BookingRead, status_code=201, tags=["bookings"])
def create_booking(data: BookingCreate, user: User = Depends(get_current_user), session: Session = Depends(get_session)) -> Booking:
    try:
        with transaction(session):
            train = session.get(Train, data.train_id)
            if not train or not train.is_active:
                raise HTTPException(status_code=404, detail="Train not found")
            sold = session.exec(select(func.coalesce(func.sum(Booking.seats), 0)).where(Booking.train_id == train.id, Booking.status == BookingStatus.confirmed)).one()
            available = train.total_seats - sold
            if data.seats > available:
                raise HTTPException(status_code=409, detail=f"Only {available} seats available")
            booking = Booking(pnr=new_pnr(session), user_id=user.id, train_id=train.id, passenger_name=data.passenger_name.strip(), passenger_age=data.passenger_age, seats=data.seats, total_fare=round(train.fare * data.seats, 2))
            session.add(booking)
            session.flush()
    except HTTPException:
        raise
    except Exception:
        session.rollback()
        raise HTTPException(status_code=409, detail="Booking could not be completed; please retry")
    session.refresh(booking)
    return booking


@app.get("/bookings", response_model=list[BookingRead], tags=["bookings"])
def my_bookings(user: User = Depends(get_current_user), session: Session = Depends(get_session)) -> list[Booking]:
    return list(session.exec(select(Booking).where(Booking.user_id == user.id).order_by(Booking.created_at.desc())).all())


@app.get("/bookings/{pnr}", response_model=BookingRead, tags=["bookings"])
def get_booking(pnr: str, user: User = Depends(get_current_user), session: Session = Depends(get_session)) -> Booking:
    booking = session.exec(select(Booking).where(Booking.pnr == pnr.upper())).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.user_id != user.id and user.role != Role.admin:
        raise HTTPException(status_code=403, detail="You cannot access this booking")
    return booking


@app.post("/bookings/{pnr}/cancel", response_model=BookingRead, tags=["bookings"])
def cancel_booking(pnr: str, user: User = Depends(get_current_user), session: Session = Depends(get_session)) -> Booking:
    try:
        with transaction(session):
            booking = session.exec(select(Booking).where(Booking.pnr == pnr.upper())).first()
            if not booking:
                raise HTTPException(status_code=404, detail="Booking not found")
            if booking.user_id != user.id and user.role != Role.admin:
                raise HTTPException(status_code=403, detail="You cannot cancel this booking")
            if booking.status == BookingStatus.cancelled:
                raise HTTPException(status_code=409, detail="Booking is already cancelled")
            booking.status = BookingStatus.cancelled
            booking.cancelled_at = datetime.now(timezone.utc)
            session.add(booking)
            session.flush()
    except HTTPException:
        raise
    session.refresh(booking)
    return booking
