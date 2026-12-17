"""Nabo Secure-tilføjelse til Home Assistant.

1. Forbinder Home Assistant med huset via koden fra appen (Enheder → Forbind hub).
2. Finder dør-, vindues- og bevægelsessensorer med navn, rum og batteri.
3. Sender åbn/luk og bevægelse til Nabo Secure, plus et livstegn hvert 5. minut.

Hub-nøglen gemmes kun i tilføjelsens egen /data-mappe og vises aldrig.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import time
from pathlib import Path

import aiohttp

from mapping import Sensor, battery_value, build_sensors, device_class_of, event_for_change, is_sensor

PAIR_URL = os.environ.get(
    "NABO_PAIR_URL", "https://xwdltkfrjvpkiyvjxrxx.supabase.co/functions/v1/hub-pair"
)
OPTIONS_FILE = Path(os.environ.get("NABO_OPTIONS", "/data/options.json"))
STATE_FILE = Path(os.environ.get("NABO_STATE", "/data/state.json"))
WS_URL = os.environ.get("NABO_WS_URL", "ws://supervisor/core/websocket")
HUB_DEVICE = "home-assistant"
HEARTBEAT_SECONDS = int(os.environ.get("NABO_HEARTBEAT_SECONDS", "300"))
REFRESH_SECONDS = 600

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("nabo_secure")


class PairingError(Exception):
    pass


class SecretRevoked(Exception):
    pass


# ---------------------------------------------------------------- tilstand
def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.chmod(tmp, 0o600)
    tmp.replace(STATE_FILE)


def normalize_code(code: str | None) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


# ---------------------------------------------------------------- parring
async def pair(session: aiohttp.ClientSession, code: str) -> dict:
    log.info("Forbinder med Nabo Secure med koden %s…", code)
    async with session.post(PAIR_URL, json={"code": code, "hub": "Home Assistant"}) as res:
        body = await res.json(content_type=None)
        if res.status == 200 and body.get("hub_secret"):
            return body
        if res.status in (400, 404):
            raise PairingError(
                "Koden virker ikke. Den er forkert eller udløbet (en kode gælder 15 minutter). "
                "Lav en ny kode i appen under Enheder → Forbind hub, sæt den ind under Konfiguration her, tryk Gem og genstart tilføjelsen."
            )
        raise PairingError(f"Nabo Secure svarede {res.status}. Prøv igen om lidt.")


async def ensure_paired(session: aiohttp.ClientSession) -> dict:
    options = load_json(OPTIONS_FILE)
    code = normalize_code(options.get("code"))
    state = load_json(STATE_FILE)

    if code and code != state.get("paired_code"):
        result = await pair(session, code)
        state = {
            "hub_secret": result["hub_secret"],
            "events_url": result["events_url"],
            "house_name": result.get("house_name"),
            "paired_code": code,
        }
        save_state(state)
        log.info("Forbundet med huset »%s«. Du kan nu lukke denne side.", state["house_name"])
    elif state.get("hub_secret"):
        log.info("Forbundet med huset »%s«.", state.get("house_name"))
    else:
        raise PairingError(
            "Ikke forbundet endnu. Åbn Nabo Secure-appen → Enheder → Forbind hub, "
            "kopiér koden, og sæt den ind under Konfiguration her. Tryk Gem og genstart tilføjelsen."
        )
    return state


# ---------------------------------------------------------------- afsendelse
class Sender:
    def __init__(self, session: aiohttp.ClientSession, state: dict):
        self.session = session
        self.url = state["events_url"]
        self.secret = state["hub_secret"]

    async def send(self, payload: dict, attempts: int = 5) -> None:
        payload = {k: v for k, v in payload.items() if v is not None}
        payload["source"] = "home-assistant"
        delay = 2.0
        for attempt in range(attempts):
            try:
                async with self.session.post(
                    self.url,
                    json=payload,
                    headers={"x-hub-secret": self.secret},
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as res:
                    if res.status == 200:
                        return
                    text = (await res.text())[:200]
                    if res.status == 401:
                        raise SecretRevoked()
                    if 400 <= res.status < 500:
                        log.warning("Afvist (%s) for %s: %s", res.status, payload.get("device"), text)
                        return
                    log.warning("Nabo Secure svarede %s – prøver igen", res.status)
            except SecretRevoked:
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                log.warning("Kunne ikke nå Nabo Secure (%s) – prøver igen", type(e).__name__)
            if attempt < attempts - 1:
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)
        log.error("Opgav at sende %s for %s", payload.get("event"), payload.get("device"))


# ---------------------------------------------------------------- Home Assistant
class HomeAssistant:
    def __init__(self, ws: aiohttp.ClientWebSocketResponse):
        self.ws = ws
        self.next_id = 1
        self.pending: dict[int, asyncio.Future] = {}
        self.event_handlers: dict[int, callable] = {}

    async def call(self, msg_type: str, **kwargs) -> object:
        msg_id = self.next_id
        self.next_id += 1
        fut = asyncio.get_running_loop().create_future()
        self.pending[msg_id] = fut
        await self.ws.send_json({"id": msg_id, "type": msg_type, **kwargs})
        return await asyncio.wait_for(fut, 60)

    async def subscribe(self, event_type: str, handler) -> None:
        msg_id = self.next_id
        self.event_handlers[msg_id] = handler
        await self.call("subscribe_events", event_type=event_type)

    async def reader(self) -> None:
        async for msg in self.ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                break
            data = json.loads(msg.data)
            if data.get("type") == "result":
                fut = self.pending.pop(data.get("id"), None)
                if fut and not fut.done():
                    if data.get("success"):
                        fut.set_result(data.get("result"))
                    else:
                        fut.set_exception(RuntimeError(str(data.get("error"))))
            elif data.get("type") == "event":
                handler = self.event_handlers.get(data.get("id"))
                if handler:
                    handler(data["event"])
        raise ConnectionError("forbindelsen til Home Assistant blev lukket")


async def connect_ha(session: aiohttp.ClientSession) -> HomeAssistant:
    token = os.environ["SUPERVISOR_TOKEN"]
    ws = await session.ws_connect(WS_URL, heartbeat=30, max_msg_size=0)
    hello = await ws.receive_json()
    if hello.get("type") != "auth_required":
        raise ConnectionError(f"uventet svar fra Home Assistant: {hello.get('type')}")
    await ws.send_json({"type": "auth", "access_token": token})
    auth = await ws.receive_json()
    if auth.get("type") != "auth_ok":
        raise ConnectionError("Home Assistant afviste adgangen")
    return HomeAssistant(ws)


# ---------------------------------------------------------------- broen
class Bridge:
    def __init__(self, ha: HomeAssistant, sender: Sender):
        self.ha = ha
        self.sender = sender
        self.sensors: dict[str, Sensor] = {}
        self.battery_entity: dict[str, str] = {}  # device_id → sensor.xxx_battery
        self.states: dict[str, str] = {}  # entity_id → seneste tilstand
        self.queue: asyncio.Queue[dict] = asyncio.Queue()
        self.refresh_soon = asyncio.Event()

    def battery_for(self, sensor: Sensor) -> int | None:
        ent = self.battery_entity.get(sensor.device_id or "")
        return battery_value(self.states.get(ent)) if ent else None

    def payload(self, sensor: Sensor, event: str) -> dict:
        return {
            "device": sensor.entity_id,
            "event": event,
            "name": sensor.name,
            "area": sensor.area,
            "kind": sensor.kind,
            "battery": self.battery_for(sensor),
        }

    async def refresh(self, announce: bool) -> None:
        entities, devices, areas, states = await asyncio.gather(
            self.ha.call("config/entity_registry/list"),
            self.ha.call("config/device_registry/list"),
            self.ha.call("config/area_registry/list"),
            self.ha.call("get_states"),
        )
        for s in states:
            self.states[s["entity_id"]] = s.get("state")
        before = set(self.sensors)
        self.sensors, self.battery_entity = build_sensors(entities, devices, areas, states)
        new = [s for eid, s in self.sensors.items() if eid not in before]
        if announce or new:
            for s in self.sensors.values() if announce else new:
                await self.queue.put(self.payload(s, "heartbeat"))
        if new and not announce:
            log.info("Ny sensor fundet: %s", ", ".join(s.name or s.entity_id for s in new))
        if announce:
            if self.sensors:
                log.info("Fandt %d sensor(er):", len(self.sensors))
                for s in sorted(self.sensors.values(), key=lambda s: (s.area or "", s.name or "")):
                    bat = self.battery_for(s)
                    log.info("  • %s (%s%s)%s", s.name or s.entity_id, s.kind,
                             f", {s.area}" if s.area else "", f" – batteri {bat}%" if bat is not None else "")
                log.info("De dukker op som nye sensorer i appen under Enheder.")
            else:
                log.info("Ingen dør-, vindues- eller bevægelsessensorer fundet endnu. "
                         "Tilføj dem i Home Assistant, så dukker de op her af sig selv.")

    def on_state_changed(self, event: dict) -> None:
        data = event.get("data") or {}
        entity_id = data.get("entity_id", "")
        new = data.get("new_state") or {}
        old = data.get("old_state") or {}
        new_state = new.get("state")
        self.states[entity_id] = new_state

        sensor = self.sensors.get(entity_id)
        if sensor is None:
            if is_sensor(entity_id, device_class_of(None, new)):
                self.refresh_soon.set()  # ukendt sensor: hent navn og rum
            return
        ev = event_for_change(sensor.kind, old.get("state"), new_state)
        if ev:
            self.queue.put_nowait(self.payload(sensor, ev))

    def on_registry_updated(self, _event: dict) -> None:
        self.refresh_soon.set()

    async def send_loop(self) -> None:
        while True:
            payload = await self.queue.get()
            if payload["event"] != "heartbeat":
                log.info("%s: %s", payload.get("name") or payload["device"], payload["event"])
            await self.sender.send(payload)

    async def heartbeat_loop(self) -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            await self.queue.put({"device": HUB_DEVICE, "event": "heartbeat", "kind": "hub", "name": "Home Assistant"})
            for s in list(self.sensors.values()):
                await self.queue.put(self.payload(s, "heartbeat"))

    async def refresh_loop(self) -> None:
        while True:
            try:
                await asyncio.wait_for(self.refresh_soon.wait(), REFRESH_SECONDS)
                await asyncio.sleep(3)  # saml flere ændringer i én opdatering
            except asyncio.TimeoutError:
                pass
            self.refresh_soon.clear()
            await self.refresh(announce=False)

    async def setup(self) -> None:
        await self.ha.subscribe("state_changed", self.on_state_changed)
        for ev in ("entity_registry_updated", "device_registry_updated", "area_registry_updated"):
            await self.ha.subscribe(ev, self.on_registry_updated)
        await self.queue.put({"device": HUB_DEVICE, "event": "heartbeat", "kind": "hub", "name": "Home Assistant"})
        await self.refresh(announce=True)

    async def run(self) -> None:
        # Læseren skal køre først — ellers kommer svarene på kaldene aldrig frem
        reader = asyncio.create_task(self.ha.reader())
        setup = asyncio.create_task(self.setup())
        await asyncio.wait([reader, setup], return_when=asyncio.FIRST_COMPLETED)
        if not setup.done():
            setup.cancel()
        if reader.done():
            reader.result()
        setup.result()

        tasks = [asyncio.create_task(c) for c in (self.send_loop(), self.heartbeat_loop(), self.refresh_loop())]
        done, pending = await asyncio.wait([reader, *tasks], return_when=asyncio.FIRST_EXCEPTION)
        for t in pending:
            t.cancel()
        for t in done:
            t.result()  # løfter fejlen videre


# ---------------------------------------------------------------- start
async def main() -> None:
    async with aiohttp.ClientSession() as session:
        try:
            state = await ensure_paired(session)
        except PairingError as e:
            log.error("%s", e)
            await asyncio.Event().wait()  # vent til brugeren genstarter med en kode

        sender = Sender(session, state)
        backoff = 5
        while True:
            started = time.monotonic()
            try:
                ha = await connect_ha(session)
                log.info("Forbundet til Home Assistant.")
                await Bridge(ha, sender).run()
            except SecretRevoked:
                log.error("Hub-nøglen er ikke længere gyldig. Forbind igen: lav en ny kode i appen "
                          "under Enheder → Forbind hub, sæt den ind her, gem og genstart.")
                await asyncio.Event().wait()
            except Exception as e:  # noqa: BLE001 – genforbind ved alle fejl
                log.warning("Mistede forbindelsen til Home Assistant (%s). Prøver igen…", e)
            if time.monotonic() - started > 120:
                backoff = 5
            await asyncio.sleep(backoff + random.random() * 2)
            backoff = min(backoff * 2, 120)


if __name__ == "__main__":
    asyncio.run(main())
