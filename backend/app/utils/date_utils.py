from datetime import UTC, datetime, timedelta, timezone

# Bolivia (La Paz) is UTC-4:00 (No Daylight Saving Time)
BOLIVIA_TZ = timezone(timedelta(hours=-4))

def now_bolivia() -> datetime:
    """Returns CURRENT time in Bolivia."""
    return datetime.now(BOLIVIA_TZ)

def bolivia_to_utc(dt: datetime) -> datetime:
    """Converts a Bolivia-local datetime (naive or aware) to UTC."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BOLIVIA_TZ)
    return dt.astimezone(UTC)

def utc_to_bolivia(dt: datetime) -> datetime:
    """Converts a UTC datetime to Bolivia local time."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(BOLIVIA_TZ)

def get_day_range_bolivia(date_str: str) -> tuple[datetime, datetime]:
    """
    Given a YYYY-MM-DD string, returns the (start_utc, end_utc)
    that matches that entire calendar day in Bolivia time.
    """
    dt = datetime.strptime(date_str, "%Y-%m-%d")

    # 00:00:00 Bolivia Local
    start_local = dt.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=BOLIVIA_TZ)
    # 23:59:59.999 Bolivia Local
    end_local = dt.replace(hour=23, minute=59, second=59, microsecond=999999, tzinfo=BOLIVIA_TZ)

    # Convert both to UTC for MongoDB queries
    return (start_local.astimezone(UTC), end_local.astimezone(UTC))

def get_range_bolivia(start_str: str, end_str: str) -> tuple[datetime, datetime]:
    """
    Given two YYYY-MM-DD strings, returns the (start_utc, end_utc)
    covering the entire period.
    """
    s_dt = datetime.strptime(start_str, "%Y-%m-%d")
    e_dt = datetime.strptime(end_str, "%Y-%m-%d")

    start_local = s_dt.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=BOLIVIA_TZ)
    end_local = e_dt.replace(hour=23, minute=59, second=59, microsecond=999999, tzinfo=BOLIVIA_TZ)

    return (start_local.astimezone(UTC), end_local.astimezone(UTC))

# Aliases for better DX and backward compatibility
get_now_bolivia = now_bolivia
convert_to_bolivia = utc_to_bolivia


_DATE_ONLY_LEN = len("YYYY-MM-DD")
_MIN_YEAR = 2000
_MAX_YEAR = 2100
_FORMATO_MSG = "Use YYYY-MM-DD o ISO 8601 (YYYY-MM-DDTHH:MM:SS[±HH:MM])."


def parse_fecha_bolivia(value: str, end_of_day: bool = False) -> datetime:
    """
    Parses a report date parameter and returns an aware UTC datetime.

    - "YYYY-MM-DD": calendar day in America/La_Paz. Returns 00:00:00 La Paz
      (or 23:59:59.999999 La Paz if end_of_day) converted to UTC.
    - Full ISO datetime: naive -> interpreted as La Paz; aware -> zone respected.

    Raises ValueError with a readable message on invalid input, on years outside
    [2000, 2100] and on datetimes that overflow when converted to UTC.
    """
    raw = (value or "").strip()
    if not raw:
        raise ValueError("Fecha vacía")
    try:
        if len(raw) == _DATE_ONLY_LEN and "T" not in raw:
            dt = datetime.strptime(raw, "%Y-%m-%d")
            if end_of_day:
                dt = dt.replace(hour=23, minute=59, second=59, microsecond=999999)
        else:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00").replace("z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"Fecha inválida '{value}'. {_FORMATO_MSG}") from exc

    if not _MIN_YEAR <= dt.year <= _MAX_YEAR:
        raise ValueError(f"Fecha fuera de rango '{value}': el año debe estar entre {_MIN_YEAR} y {_MAX_YEAR}.")
    try:
        utc = bolivia_to_utc(dt)
    except OverflowError as exc:
        raise ValueError(f"Fecha fuera de rango '{value}'.") from exc
    return utc
