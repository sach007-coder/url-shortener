from datetime import date

from pydantic import BaseModel


class DailyCount(BaseModel):
    day: date
    clicks: int


class CountItem(BaseModel):
    name: str
    clicks: int


class LinkStats(BaseModel):
    total_clicks: int
    clicks_per_day: list[DailyCount]
    top_referrers: list[CountItem]
    devices: list[CountItem]
