"""BZ Alert - Aurora alert service monitoring NOAA solar wind Bz component.

When Bz (interplanetary magnetic field north-south component) goes negative/south,
it allows solar wind energy into Earth's magnetosphere = aurora time!

Thresholds:
- Bz < -5 nT: Minor activity, aurora at high latitudes (Alaska, Canada)
- Bz < -10 nT: Moderate storm, aurora at mid-latitudes (northern US)
- Bz < -15 nT: Strong storm, aurora visible further south
- Bz < -20 nT: Major storm, aurora at low latitudes
"""

import os
import asyncio
from datetime import datetime, timedelta
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

# NOAA Solar Wind Data
NOAA_MAG_URL = "https://services.swpc.noaa.gov/products/solar-wind/mag-1-day.json"

# Pushover
PUSHOVER_API_URL = "https://api.pushover.net/1/messages.json"
PUSHOVER_USER_KEY = os.getenv("PUSHOVER_USER_KEY", "ucoe55pwzhquykqp7s86af4q31u2xt")
PUSHOVER_API_TOKEN = os.getenv("PUSHOVER_API_TOKEN")

# Alert thresholds (Bz in nT, negative = southward = good for aurora)
BZ_ALERT_THRESHOLD = float(os.getenv("BZ_ALERT_THRESHOLD", "-10"))  # Default: -10 nT
BZ_STRONG_THRESHOLD = float(os.getenv("BZ_STRONG_THRESHOLD", "-15"))  # Strong storm
BZ_MAJOR_THRESHOLD = float(os.getenv("BZ_MAJOR_THRESHOLD", "-20"))  # Major storm

# Polling interval in seconds
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "60"))  # Check every minute

# Cooldown to avoid alert spam (minutes)
ALERT_COOLDOWN = int(os.getenv("ALERT_COOLDOWN", "30"))

# State
last_alert_time: datetime | None = None
last_bz_value: float | None = None
monitoring_task: asyncio.Task | None = None


class BzStatus(BaseModel):
    """Current Bz status."""

    bz: float
    timestamp: str
    alert_level: str  # none, minor, moderate, strong, major
    last_alert: str | None


async def fetch_bz() -> tuple[float, str]:
    """Fetch latest Bz value from NOAA."""
    async with httpx.AsyncClient() as client:
        response = await client.get(NOAA_MAG_URL, timeout=30)
        response.raise_for_status()
        data = response.json()

        # Data format: [["time_tag","bx_gsm","by_gsm","bz_gsm",...], [values...], ...]
        # Get the most recent reading (last row)
        if len(data) < 2:
            raise ValueError("No data from NOAA")

        latest = data[-1]
        # Columns: time_tag(0), bx_gsm(1), by_gsm(2), bz_gsm(3), ...
        timestamp = latest[0]
        bz = float(latest[3]) if latest[3] else 0.0

        return bz, timestamp


def get_alert_level(bz: float) -> str:
    """Determine alert level from Bz value."""
    if bz <= BZ_MAJOR_THRESHOLD:
        return "major"
    elif bz <= BZ_STRONG_THRESHOLD:
        return "strong"
    elif bz <= BZ_ALERT_THRESHOLD:
        return "moderate"
    elif bz < -5:
        return "minor"
    return "none"


async def send_pushover(message: str, title: str, priority: int = 2) -> dict:
    """Send Pushover notification."""
    if not PUSHOVER_API_TOKEN:
        print(f"[ALERT] {title}: {message} (Pushover not configured)")
        return {"status": "skipped", "reason": "no_token"}

    payload = {
        "token": PUSHOVER_API_TOKEN,
        "user": PUSHOVER_USER_KEY,
        "message": message,
        "title": title,
        "priority": priority,
        "sound": "siren" if priority == 2 else "cosmic",
    }

    if priority == 2:  # Emergency
        payload["retry"] = 60  # Retry every 60 seconds
        payload["expire"] = 3600  # Expire after 1 hour

    async with httpx.AsyncClient() as client:
        response = await client.post(PUSHOVER_API_URL, data=payload)
        return response.json()


async def check_and_alert():
    """Check Bz and send alert if threshold crossed."""
    global last_alert_time, last_bz_value

    try:
        bz, timestamp = await fetch_bz()
        last_bz_value = bz
        level = get_alert_level(bz)

        print(f"[{datetime.utcnow().isoformat()}] Bz: {bz:.1f} nT, Level: {level}")

        if level == "none":
            return

        # Check cooldown
        if last_alert_time:
            cooldown_until = last_alert_time + timedelta(minutes=ALERT_COOLDOWN)
            if datetime.utcnow() < cooldown_until:
                print(f"  Skipping alert (cooldown until {cooldown_until.isoformat()})")
                return

        # Build alert message
        emoji = {"minor": "🟡", "moderate": "🟠", "strong": "🔴", "major": "⚠️🔴"}
        priority_map = {"minor": 0, "moderate": 1, "strong": 2, "major": 2}

        title = f"{emoji.get(level, '')} Aurora Alert: Bz {bz:.1f} nT"
        message = (
            f"Bz has gone southward to {bz:.1f} nT!\n\n"
            f"Alert level: {level.upper()}\n"
            f"Time: {timestamp}\n\n"
        )

        if level == "major":
            message += "🚨 MAJOR STORM - Aurora visible at low latitudes!"
        elif level == "strong":
            message += "Strong storm - Good aurora chance at mid-latitudes!"
        elif level == "moderate":
            message += "Moderate activity - Aurora possible at mid-latitudes."
        else:
            message += "Minor activity - Check high latitude cams."

        result = await send_pushover(message, title, priority=priority_map.get(level, 1))
        last_alert_time = datetime.utcnow()
        print(f"  Alert sent: {result}")

    except Exception as e:
        print(f"Error checking Bz: {e}")


async def monitoring_loop():
    """Background loop to check Bz."""
    print(f"Starting Bz monitoring (threshold: {BZ_ALERT_THRESHOLD} nT, interval: {POLL_INTERVAL}s)")
    while True:
        await check_and_alert()
        await asyncio.sleep(POLL_INTERVAL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start/stop background monitoring."""
    global monitoring_task
    monitoring_task = asyncio.create_task(monitoring_loop())
    yield
    if monitoring_task:
        monitoring_task.cancel()


app = FastAPI(
    title="BZ Alert",
    description="Aurora alert service - monitors NOAA solar wind Bz",
    lifespan=lifespan
)


@app.get("/")
async def root():
    """Health check with current status."""
    return {
        "status": "ok",
        "service": "bz-alert",
        "last_bz": last_bz_value,
        "threshold": BZ_ALERT_THRESHOLD,
        "last_alert": last_alert_time.isoformat() if last_alert_time else None,
    }


@app.get("/status")
async def status() -> BzStatus:
    """Get current Bz status."""
    try:
        bz, timestamp = await fetch_bz()
        return BzStatus(
            bz=bz,
            timestamp=timestamp,
            alert_level=get_alert_level(bz),
            last_alert=last_alert_time.isoformat() if last_alert_time else None,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/test")
async def test_alert():
    """Send a test notification (high priority, not emergency)."""
    result = await send_pushover(
        message=f"Test alert from BZ Alert.\nCurrent threshold: {BZ_ALERT_THRESHOLD} nT",
        title="🧪 BZ Alert Test",
        priority=1
    )
    return {"status": "sent", "result": result}


@app.post("/check")
async def force_check():
    """Force an immediate Bz check."""
    await check_and_alert()
    return {
        "checked": True,
        "bz": last_bz_value,
        "level": get_alert_level(last_bz_value) if last_bz_value else "unknown",
    }
