# Python Patterns (adapted from ECC)

Ekstenzija `ecc/PATTERNS.md` za Python.

## Repository Pattern sa SQLAlchemy
```python
class AppointmentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def find_by_id(self, id: int) -> Appointment | None:
        ...

    async def save(self, appointment: Appointment) -> Appointment:
        ...
```

## Service Layer
```python
class BookingService:
    def __init__(self, repo: AppointmentRepository):
        self.repo = repo

    async def create_booking(self, ...) -> Appointment:
        # Business logic here
        ...
```

## Dataclasses as DTOs
```python
@dataclass
class SlotResponse:
    date: date
    start_time: time
    end_time: time
    available: bool
```

## Context Managers
- `async with session.begin():` za transakcije
- `async with bot:` za bot lifecycle
