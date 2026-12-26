from pydantic import BaseModel, ConfigDict, Field


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Forecast(Model):
    morning_temp_c: float
    day_min_c: float
    day_max_c: float
    precipitation_probability: int = Field(ge=0, le=100)
    will_rain: bool


class Command(Model):
    name: str
    args: tuple[str, ...] = ()
    chat_id: int
    message_id: int


class Button(Model):
    text: str
    callback_data: str
