from typing import Protocol

from briefing_agent.domain import Forecast


class WeatherProvider(Protocol):
    async def forecast(self, latitude: float, longitude: float) -> Forecast: ...
