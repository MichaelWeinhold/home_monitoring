from pydantic import ValidationError

PREFIX = "Value error, "


def complaints(error: ValidationError) -> str:
    found = []
    for item in error.errors(include_url=False, include_input=False):
        where = ".".join(str(part) for part in item["loc"])
        message = item["msg"].removeprefix(PREFIX)
        found.append(f"{where}: {message}" if where else message)
    return "; ".join(found)
