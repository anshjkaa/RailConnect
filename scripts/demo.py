"""Print a safe HTTP request sequence for a manual Swagger/curl demo."""
print('''RailConnect demo (run the server with: uvicorn app.main:app --reload)

1. Open http://127.0.0.1:8000/docs
2. Initialize credentials locally from .env (do not paste them into screenshots).
3. POST /auth/token as admin, authorize Swagger, add stations and a train.
4. POST /auth/register as a passenger; log in and authorize with that token.
5. GET /trains/search?source=<id>&destination=<id>
6. POST /bookings with {"train_id": <id>, "passenger_name": "Demo Passenger", "passenger_age": 20, "seats": 1}
7. Copy the response PNR, inspect GET /bookings/{pnr}, then POST /bookings/{pnr}/cancel.
8. Search again to confirm the cancelled seat is available.
''')
