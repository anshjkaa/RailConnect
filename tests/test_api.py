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


def test_root_and_health_endpoints(client):
    root = client.get("/")
    assert root.status_code == 200
    assert root.json() == {"message": "RailConnect API", "docs": "/docs", "health": "/health"}
    assert client.get("/health").json() == {"status": "ok"}
    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    security = openapi.json()["components"]["securitySchemes"]["HTTPBearer"]
    assert security == {"type": "http", "scheme": "bearer"}
    assert "flows" not in security


def test_admin_only_management_and_duplicate_conflict(client):
    register(client)
    assert client.post("/stations", json={"code":"AAA","name":"Alpha Station","city":"Alpha"}).status_code == 401
    headers = {"Authorization": f"Bearer {admin_token(client)}"}
    payload = {"code":"AAA","name":"Alpha Station","city":"Alpha"}
    assert client.post("/stations", headers=headers, json=payload).status_code == 201
    assert client.post("/stations", headers=headers, json=payload).status_code == 409
    assert client.post("/stations", headers={"Authorization": f"Bearer {token(client)}"}, json={**payload,"code":"BBB"}).status_code == 403
    station = client.get("/stations").json()[0]
    assert station["code"] == "AAA"
    assert client.get(f"/stations/{station['id']}").status_code == 200
    assert client.patch(f"/stations/{station['id']}", headers=headers, json={"city":"New Alpha"}).json()["city"] == "New Alpha"
    assert client.delete(f"/stations/{station['id']}", headers=headers).status_code == 204
    assert client.get("/stations/999").status_code == 404


def test_duplicate_train_number_returns_conflict(client):
    train = seed_route(client)
    admin = {"Authorization": f"Bearer {admin_token(client)}"}
    duplicate = {
        "number": train["number"],
        "name": "Duplicate Train",
        "source_station_id": train["source_station_id"],
        "destination_station_id": train["destination_station_id"],
        "departure_time": "17:00",
        "arrival_time": "09:00",
        "total_seats": 10,
        "fare": 1200,
    }

    response = client.post("/trains", headers=admin, json=duplicate)

    assert response.status_code == 409
    assert response.json() == {"detail": "Train number already exists"}


def test_train_admin_crud_validation_and_preserve_booked_history(client):
    register(client)
    train = seed_route(client)
    admin = {"Authorization": f"Bearer {admin_token(client)}"}
    assert client.get(f"/trains/{train['id']}").status_code == 200
    assert client.delete(f"/stations/{train['source_station_id']}", headers=admin).status_code == 409
    changed = client.patch(f"/trains/{train['id']}", headers=admin, json={"name":"Updated Rajdhani","fare":1600})
    assert changed.status_code == 200 and changed.json()["name"] == "Updated Rajdhani"
    assert client.patch(f"/trains/{train['id']}", headers=admin, json={"departure_time":"25:90"}).status_code == 422
    assert client.patch(f"/trains/{train['id']}", headers=admin, json={"source_station_id":train["destination_station_id"]}).status_code == 422
    assert client.delete(f"/trains/{train['id']}", headers=admin).status_code == 204
    assert client.get(f"/trains/{train['id']}").status_code == 404

    stations = client.get("/stations").json()
    second_train = client.post("/trains", headers=admin, json={"number":"12953","name":"History Express","source_station_id":stations[0]["id"],"destination_station_id":stations[1]["id"],"departure_time":"18:00","arrival_time":"09:00","total_seats":3,"fare":1200,"travel_date":str(date.today())})
    assert second_train.status_code == 201
    train = second_train.json()
    passenger = {"Authorization": f"Bearer {token(client)}"}
    booking = client.post("/bookings", headers=passenger, json={"train_id":train["id"],"passenger_name":"History Passenger","passenger_age":30,"seats":1})
    assert booking.status_code == 201
    assert client.patch(f"/trains/{train['id']}", headers=admin, json={"total_seats":0}).status_code == 422
    assert client.patch(f"/trains/{train['id']}", headers=admin, json={"total_seats":1}).status_code == 200
    assert client.patch(f"/trains/{train['id']}", headers=admin, json={"total_seats":0}).status_code == 422
    assert client.delete(f"/trains/{train['id']}", headers=admin).status_code == 409
    assert client.get("/bookings", headers=passenger).json()[0]["pnr"] == booking.json()["pnr"]


def test_jwt_expiry_bad_token_admin_booking_access_and_invalid_inputs(client):
    import jwt
    from datetime import datetime, timedelta, timezone
    from app.config import get_settings

    register(client)
    bad = {"Authorization": "Bearer not-a-jwt"}
    assert client.get("/auth/me", headers=bad).status_code == 401
    expired = jwt.encode({"sub":"1","exp":datetime.now(timezone.utc)-timedelta(seconds=1)}, get_settings().jwt_secret_key, algorithm="HS256")
    assert client.get("/auth/me", headers={"Authorization":f"Bearer {expired}"}).status_code == 401
    train = seed_route(client)
    passenger_headers = {"Authorization":f"Bearer {token(client)}"}
    data = {"train_id":train["id"],"passenger_name":"Passenger","passenger_age":20,"seats":1}
    assert client.post("/bookings", headers=passenger_headers, json={**data,"seats":0}).status_code == 422
    assert client.post("/bookings", headers=passenger_headers, json={**data,"passenger_age":121}).status_code == 422
    booked = client.post("/bookings", headers=passenger_headers, json=data)
    assert booked.status_code == 201
    admin_headers = {"Authorization":f"Bearer {admin_token(client)}"}
    assert client.get(f"/bookings/{booked.json()['pnr']}", headers=admin_headers).status_code == 200


def test_train_search_date_and_missing_station_validation(client):
    train = seed_route(client)
    today = client.get(f"/trains/search?source={train['source_station_id']}&destination={train['destination_station_id']}&travel_date={date.today()}")
    assert today.status_code == 200 and len(today.json()) == 1
    wrong_date = client.get(f"/trains/search?source={train['source_station_id']}&destination={train['destination_station_id']}&travel_date=2035-01-01")
    assert wrong_date.status_code == 200 and wrong_date.json() == []
    admin = {"Authorization":f"Bearer {admin_token(client)}"}
    payload = {"number":"BAD1","name":"Bad Route","source_station_id":999,"destination_station_id":1000,"departure_time":"09:00","arrival_time":"10:00","total_seats":10,"fare":100}
    assert client.post("/trains", headers=admin, json=payload).status_code == 404
    assert client.get(f"/trains/search?source=-1&destination=2").status_code == 422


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


def test_passenger_cannot_book_inactive_train(client):
    register(client)
    train = seed_route(client)
    admin = {"Authorization": f"Bearer {admin_token(client)}"}
    deactivated = client.patch(f"/trains/{train['id']}", headers=admin, json={"is_active": False})
    assert deactivated.status_code == 200

    passenger = {"Authorization": f"Bearer {token(client)}"}
    response = client.post(
        "/bookings",
        headers=passenger,
        json={"train_id": train["id"], "passenger_name": "Test Passenger", "passenger_age": 25, "seats": 1},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Train not found"}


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


def test_concurrent_last_seat_booking_succeeds_once(client):
    register(client)
    train = seed_route(client)
    admin = {"Authorization":f"Bearer {admin_token(client)}"}
    assert client.patch(f"/trains/{train['id']}", headers=admin, json={"total_seats":1}).status_code == 200
    headers = {"Authorization":f"Bearer {token(client)}"}
    payload = {"train_id":train["id"],"passenger_name":"Last Seat","passenger_age":25,"seats":1}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post("/bookings", headers=headers, json=payload).status_code, range(2)))
    assert sorted(results) == [201, 409]
    assert client.get(f"/trains/search?source={train['source_station_id']}&destination={train['destination_station_id']}").json()[0]["available_seats"] == 0
