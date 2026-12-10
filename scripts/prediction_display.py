from datetime import datetime


def format_prediction_time(predicted_at: datetime, started_at: datetime) -> str:
    days_later = (predicted_at.date() - started_at.date()).days
    if days_later == 1:
        return f"翌日 {predicted_at:%H:%M}"
    if days_later > 1:
        return f"{days_later}日後 {predicted_at:%H:%M}"
    return f"{predicted_at:%H:%M}"
