from datetime import datetime


def raised(at: datetime, delivered: datetime) -> str:
    local = at.astimezone()
    if local.date() == delivered.astimezone().date():
        return f"{local:%H:%M}"
    return f"{local:%Y-%m-%d %H:%M}"
