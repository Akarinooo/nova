import datetime, math

def run(date=None, **kwargs):
    if date:
        d = datetime.datetime.strptime(date, "%Y-%m-%d").replace(hour=21)
    else:
        d = datetime.datetime.now().replace(hour=21)
    ref = datetime.datetime(2000, 1, 6, 18, 14)
    syn = 29.530588853
    age = ((d - ref).total_seconds() / 86400) % syn
    illum = (1 - math.cos(2 * math.pi * age / syn)) / 2 * 100
    names = [(1.85, "new moon"), (5.54, "waxing crescent"), (9.23, "first quarter"),
             (12.92, "waxing gibbous"), (16.61, "full moon"), (20.3, "waning gibbous"),
             (23.99, "last quarter"), (27.68, "waning crescent"), (99, "new moon")]
    name = next(n for lim, n in names if age < lim)
    return f"{name}, about {illum:.0f} percent illuminated, moon age {age:.1f} days"