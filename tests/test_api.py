from concurrent.futures import ThreadPoolExecutor
from datetime import date

from sqlmodel import Session, select

from app.database import transaction
from app.models import Booking, BookingStatus, Role, Station, Train, User
from app.security import verify_password
from tests.conftest import TEST_ENGINE


def register(client, email="passenger@example.com"):
    r = client.post("/auth/register", json={"email": email, "full_name": "Test Passenger", "password": "PassengerPass123!"})
    assert r.status_code == 201, r.text
    return r.json()


def token(client, email="passenger@example.com", password="PassengerPass123!"):
    r = client.post("/auth/token", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def admin_token(client):
    r = client.post("/auth/token", json={"email": "admin@railconnect.example", "password": "TestAdminPassword123!"})
    assert r.status_code == 200
    return r.json()["access_token"]


def seed_route(client):
    admin = admin_token(client)
    headers = {"Authorization": f"Bearer {admin}"}
    a = client.post("/stations", headers=headers, json={"code": "NDLS", "name": "New Delhi", "city": "Delhi"}).json()
    b = client.post("/stations", headers=headers, json={"code": "BCT", "name": "Mumbai Central", "city": "Mumbai"}).json()
    train = client.post("/trains", headers=headers, json={"number": "12952", "name": "Mumbai Rajdhani", "source_station_id": a["id"], "destination_station_id": b["id"], "departure_time": "16:55", "arrival_time": "08:35", "total_seats": 3, "fare": 1500, "travel_date": str(date.today())})
    assert train.status_code == 201, train.text
    return train.json()


def test_auth_hashes_password_and_rejects_bad_login(client):
    user = register(client)
    assert user["role"] == "passenger"
    with Session(TEST_ENGINE) as s:
        record = s.exec(select(User).where(User.email == user["email"])).one()
        assert record.hashed_password != "PassengerPass123!"
        assert verify_password("PassengerPass123!", record.hashed_password)
    assert client.post("/auth/token", json={"email": user["email"], "password": "incorrect-password"}).status_code == 401
    assert client.get("/auth/me").status_code == 401


def test_admin_only_management_and_duplicate_conflict(client):
    register(client)
    assert client.post("/stations", json={"code":"AAA","name":"Alpha Station","city":"Alpha"}).status_code == 401
    headers = {"Authorization": f"Bearer {admin_token(client)}"}
    payload = {"code":"AAA","name":"Alpha Station","city":"Alpha"}
    assert client.post("/stations", headers=headers, json=payload).status_code == 201
    assert client.post("/stations", headers=headers, json=payload).status_code == 409
    assert client.post("/stations", headers={"Authorization": f"Bearer {token(client)}"}, json={**payload,"code":"BBB"}).status_code == 403


def test_search_booking_pnr_ownership_cancellation_and_seat_release(client):
    register(client)
    train = seed_route(client)
    passenger = {"Authorization": f"Bearer {token(client)}"}
    results = client.get(f"/trains/search?source={train['source_station_id']}&destination={train['destination_station_id']}")
    assert results.status_code == 200 and results.json()[0]["available_seats"] == 3
    booked = client.post("/bookings", headers=passenger, json={"train_id":train["id"],"passenger_name":"A Passenger","passenger_age":20,"seats":2})
    assert booked.status_code == 201, booked.text
    data = booked.json()
    assert data["pnr"].startswith("RC") and len(data["pnr"]) == 10
    assert data["total_fare"] == 3000
    assert client.get(f"/bookings/{data['pnr']}", headers=passenger).status_code == 200
    assert client.get(f"/trains/search?source={train['source_station_id']}&destination={train['destination_station_id']}").json()[0]["available_seats"] == 1
    assert client.post("/bookings", headers=passenger, json={"train_id":train["id"],"passenger_name":"Overbook","passenger_age":20,"seats":2}).status_code == 409
    register(client, "other@example.com")
    other = {"Authorization": f"Bearer {token(client, 'other@example.com')}"}
    assert client.get(f"/bookings/{data['pnr']}", headers=other).status_code == 403
    assert client.post(f"/bookings/{data['pnr']}/cancel", headers=other).status_code == 403
    cancelled = client.post(f"/bookings/{data['pnr']}/cancel", headers=passenger)
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    assert client.post(f"/bookings/{data['pnr']}/cancel", headers=passenger).status_code == 409
    assert client.get(f"/trains/search?source={train['source_station_id']}&destination={train['destination_station_id']}").json()[0]["available_seats"] == 3


def test_invalid_route_and_missing_train_errors(client):
    register(client)
    headers = {"Authorization": f"Bearer {token(client)}"}
    assert client.get("/trains/search?source=1&destination=1").status_code == 422
    assert client.post("/bookings", headers=headers, json={"train_id":999,"passenger_name":"X","passenger_age":20,"seats":1}).status_code == 404


def test_sqlite_immediate_transaction_serializes_seat_allocation(client):
    register(client)
    train = seed_route(client)
    headers = {"Authorization": f"Bearer {token(client)}"}
    payload = {"train_id":train["id"],"passenger_name":"Concurrent","passenger_age":21,"seats":2}
    def book(_):
        return client.post("/bookings", headers=headers, json=payload).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(book, range(2)))
    assert sorted(statuses) == [201, 409]
    with Session(TEST_ENGINE) as s:
        assert sum(b.seats for b in s.exec(select(Booking).where(Booking.train_id == train["id"], Booking.status == BookingStatus.confirmed)).all()) == 2
