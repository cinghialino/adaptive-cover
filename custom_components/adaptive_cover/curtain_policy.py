"""Measured-light adapter for the existing Adaptive Cover controller.

Only enabled when the entry has a position_entity option. Native cover/hub,
manual override, security and switches then operate the actual assigned motors.
"""
from __future__ import annotations
import asyncio
import datetime as dt
import math
import logging
from zoneinfo import ZoneInfo
from homeassistant.helpers.event import async_track_time_interval
from .curtain_core import decide

_LOGGER = logging.getLogger(__name__)

class CurtainPolicy:
    def __init__(self, coordinator):
        self.c = coordinator
        self.hass = coordinator.hass
        self.lock = asyncio.Lock()
        self.last_command = {}
        self.inflight = {}
        self.retries = {}
        self.last_reason = "initializing"
        self.closed = False
        self.generation = 0
        self.was_security = False
        self.manual_target = None
        coordinator.config_entry.async_on_unload(self.close)
        coordinator.config_entry.async_on_unload(async_track_time_interval(
            self.hass, self.tick, dt.timedelta(seconds=30)))

    @property
    def options(self):
        return self.c.config_entry.options

    def close(self):
        self.closed = True
        for task in self.retries.values():
            task.cancel()
        self.retries.clear()

    async def tick(self, now):
        self.c.state_change = True
        await self.c.async_request_refresh()

    def numeric(self, value):
        try:
            number = float(value)
            return number if math.isfinite(number) else None
        except (TypeError, ValueError):
            return None

    def occupancy(self):
        s = self.hass.states.get(self.options.get("presence_entity", ""))
        if s is None or s.state in ("unknown", "unavailable"):
            return None
        if s.entity_id.startswith("zone."):
            n = self.numeric(s.state)
            return None if n is None else n > 0
        if s.state in ("on", "home"):
            return True
        if s.state in ("off", "not_home"):
            return False
        return None

    def paused(self):
        for entity in self.options.get("pause_entities", []):
            s = self.hass.states.get(entity)
            if s is None or s.state != "off":
                return True
        timer = self.options.get("manual_timer")
        if timer:
            s = self.hass.states.get(timer)
            if s is None or s.state != "idle":
                return True
        return False

    def decision(self, entity):
        now = dt.datetime.now(dt.UTC)
        local = now.astimezone(ZoneInfo(self.hass.config.time_zone))
        physical = self.hass.states.get(entity)
        position = self.numeric(physical.attributes.get("current_position")) if physical else None
        if physical is None or physical.state in ("unknown", "unavailable") or position is None:
            return None
        source = self.hass.states.get(self.options.get("position_entity", ""))
        target = self.numeric(source.state) if source else None
        age = (now - source.last_changed).total_seconds() if source else 0
        lux = self.hass.states.get(self.options.get("lux_entity", ""))
        valid = lux is not None and self.numeric(lux.state) is not None and (now - lux.last_updated).total_seconds() < 900
        sun = self.hass.states.get("sun.sun")
        opener = self.options.get("opening_presence_entity")
        s = self.hass.states.get(opener) if opener else None
        home = not opener or (s is not None and s.state == "home")
        morning = dt.time.fromisoformat(self.options.get("morning_time", "08:00:00"))
        start = dt.time.fromisoformat(self.options.get("start_time", "08:45:00"))
        return decide(clock=local.time().replace(tzinfo=None), sun=sun.state if sun else None,
                      position=position, daylight_target=target, daylight_age=age,
                      lux_valid=valid, opening_presence=home,
                      security=bool(self.c.security_toggle), occupancy=self.occupancy(),
                      paused=self.paused(), morning=morning, start=start,
                      morning_position=int(self.options.get("morning_position", 10)),
                      night_position=int(self.options.get("sunset_position", 15)))

    def display_target(self):
        for entity in self.c.entities:
            decision = self.decision(entity)
            if decision is not None and decision.target is not None:
                return decision.target
        source = self.hass.states.get(self.options.get("position_entity", ""))
        value = self.numeric(source.state) if source else None
        return int(value) if value is not None and 0 <= value <= 100 else 0

    async def reconcile(self):
        if not self.c.control_toggle:
            self.last_reason = "automatic_control_off"
            return
        security_now = bool(self.c.security_toggle) and self.occupancy() is False
        returning = self.was_security and not security_now
        self.was_security = security_now
        for entity in self.c.entities:
            if self.closed or not self.c.control_toggle:
                return
            if self.c.manager.is_cover_manual(entity):
                self.last_reason = "manual_override"
                continue
            d = self.decision(entity)
            if d is None:
                self.last_reason = "motor_unavailable"
                continue
            self.last_reason = d.reason
            if d.target is None:
                continue
            position = self.c._get_current_position(entity)
            if position is None or abs(position - d.target) < (3 if d.immediate else 10):
                continue
            if self.inflight.get(entity) == d.target and entity in self.retries:
                continue
            age = (dt.datetime.now(dt.UTC) - self.last_command.get(entity, dt.datetime.min.replace(tzinfo=dt.UTC))).total_seconds()
            if not d.immediate and not returning and age < self.options.get("delta_time", 3) * 60:
                continue
            await self.move(entity, d.target, manual=False)

    async def pause_manual(self):
        now = dt.datetime.now(dt.UTC)
        for entity in self.c.entities:
            self.c.manager.mark_manual_control(entity)
            self.c.manager.manual_control_time[entity] = now
        timer = self.options.get("manual_timer")
        if timer:
            await self.hass.services.async_call("timer", "start", {"entity_id": timer, "duration": "00:30:00"}, blocking=True)

    async def resume(self):
        self.manual_target = None
        self.generation += 1
        for task in self.retries.values():
            task.cancel()
        self.retries.clear()
        self.inflight.clear()
        self.last_command.clear()
        for entity in self.c.entities:
            self.c.manager.reset(entity)
        timer = self.options.get("manual_timer")
        if timer:
            await self.hass.services.async_call("timer", "cancel", {"entity_id": timer}, blocking=True)
        await self.reconcile()

    async def manual_group(self, target):
        self.manual_target = int(target)
        self.generation += 1
        generation = self.generation
        await self.pause_manual()
        for entity in self.c.entities:
            if self.generation != generation:
                break
            await self.move(entity, target, manual=True)
        self.c.async_update_listeners()

    async def manual_move(self, entity, target):
        self.manual_target = int(target)
        await self.pause_manual()
        await self.move(entity, target, manual=True)
        self.c.async_update_listeners()

    async def move(self, entity, target, *, manual, retry=False):
        target = max(0, min(100, int(target)))
        async with self.lock:
            if self.closed:
                return
            if not manual:
                d = self.decision(entity)
                if not self.c.control_toggle or self.c.manager.is_cover_manual(entity) or d is None or d.target != target:
                    return
            s = self.hass.states.get(entity)
            if s is None or s.state in ("unknown", "unavailable"):
                _LOGGER.error("Cannot move unavailable curtain %s", entity)
                return
            position = self.numeric(s.attributes.get("current_position"))
            already_closed = target == 0 and (s.state == "closed" or s.attributes.get("is_closed") is True)
            if (already_closed or (position is not None and abs(position - target) <= 2)) and s.attributes.get("last_run_success") is not False:
                return
            previous = self.retries.pop(entity, None)
            if previous is not None and previous is not asyncio.current_task():
                previous.cancel()
            self.inflight[entity] = target
            self.c.wait_for_target[entity] = True
            self.c.target_call[entity] = target
            self.last_command[entity] = dt.datetime.now(dt.UTC)
            try:
                await self.hass.services.async_call("cover", "set_cover_position", {"entity_id": entity, "position": target}, blocking=True)
            except Exception:
                _LOGGER.exception("Curtain command failed for %s → %s", entity, target)
            if not retry:
                self.retries[entity] = self.hass.async_create_task(self.verify(entity, target, manual))
            await asyncio.sleep(3)

    async def verify(self, entity, target, manual):
        try:
            await asyncio.sleep(25)
            if self.closed or self.inflight.get(entity) != target:
                return
            s = self.hass.states.get(entity)
            if s is None or s.state in ("unknown", "unavailable"):
                return
            position = self.numeric(s.attributes.get("current_position"))
            if position is None or abs(position - target) > 5 or s.attributes.get("last_run_success") is False:
                await self.move(entity, target, manual=manual, retry=True)
                await asyncio.sleep(25)
                s = self.hass.states.get(entity)
                if s is None or self.numeric(s.attributes.get("current_position")) is None or abs(float(s.attributes["current_position"]) - target) > 5 or s.attributes.get("last_run_success") is False:
                    _LOGGER.error("Curtain %s did not reach requested %s after retry", entity, target)
        finally:
            if self.retries.get(entity) is asyncio.current_task():
                self.retries.pop(entity, None)
                if self.inflight.get(entity) == target:
                    self.c.wait_for_target[entity] = False

    async def cover_changed(self, event):
        new, old = event.new_state, event.old_state
        if new is None or old is None:
            return
        p, previous = new.attributes.get("current_position"), old.attributes.get("current_position")
        if p is None or p == previous or new.state in ("unavailable", "unknown"):
            return
        entity = event.entity_id
        if new.context.user_id is not None:
            await self.pause_manual()
            return
        target = self.inflight.get(entity)
        if target is not None and self.c.wait_for_target.get(entity):
            if abs(p - target) <= 5:
                self.c.wait_for_target[entity] = False
            return
        if target is not None and p == target:
            return
        await self.pause_manual()

    async def stop(self):
        self.manual_target = None
        self.generation += 1
        for task in self.retries.values():
            task.cancel()
        self.retries.clear()
        self.inflight.clear()
        await self.pause_manual()
        for entity in self.c.entities:
            await self.hass.services.async_call("cover", "stop_cover", {"entity_id": entity}, blocking=True)
