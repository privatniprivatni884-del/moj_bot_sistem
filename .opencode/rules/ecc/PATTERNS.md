# Obrasci (adapted from ECC)

## Repository Pattern
- Enkapsulacija data pristupa iza konzistentnog interfejsa
- SQLAlchemy sesije su repository implementacija

## Service Layer
- Poslovna logika u service klasama
- Ne u bot handler-ima
- Handler → Service → Repository

## API Response Format
Konzistentan envelope za sve bot→bot odgovore:
```python
@dataclass
class BotResponse:
    success: bool
    data: dict | None = None
    error: str | None = None
```

## Python specifično
- Dataclasses za DTO-e: `@dataclass(frozen=True)` za immutable
- Protocol za duck typing
- Context managers (`with` statement) za resource management
