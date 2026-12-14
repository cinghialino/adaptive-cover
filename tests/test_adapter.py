"""Behavior tests against HA-like states/services; no hardware or network."""
import unittest,sys,types,importlib.util,datetime,asyncio
from pathlib import Path
from unittest.mock import patch,AsyncMock
root=Path(__file__).resolve().parents[1]/'custom_components/adaptive_cover'
package=types.ModuleType('curtain_adapter');package.__path__=[str(root)];sys.modules['curtain_adapter']=package
fake_event=types.ModuleType('homeassistant.helpers.event');fake_event.async_track_time_interval=lambda *a:lambda:None
sys.modules['homeassistant.helpers.event']=fake_event
for name in ['curtain_core','curtain_policy']:
 spec=importlib.util.spec_from_file_location('curtain_adapter.'+name,root/(name+'.py'));module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
Policy=sys.modules['curtain_adapter.curtain_policy'].CurtainPolicy

class State:
 def __init__(self,entity,state,attrs=None):
  self.entity_id=entity;self.state=state;self.attributes=attrs or {};self.last_changed=datetime.datetime.now(datetime.UTC)-datetime.timedelta(minutes=10);self.last_updated=datetime.datetime.now(datetime.UTC);self.context=types.SimpleNamespace(user_id=None)
class Manager:
 def __init__(self):self.manual={};self.manual_control_time={}
 def mark_manual_control(self,e):self.manual[e]=True
 def is_cover_manual(self,e):return self.manual.get(e,False)
 def reset(self,e):self.manual[e]=False
class Services:
 def __init__(self,states):self.states=states;self.calls=[]
 async def async_call(self,domain,service,data,blocking=False):
  self.calls.append((domain,service,dict(data)))
  s=self.states[data['entity_id']]
  if domain=='cover' and service=='set_cover_position':s.attributes.update(current_position=data['position'],last_run_success=True)
  if domain=='timer':s.state='idle' if service=='cancel' else 'active'
class Deferred:
 def cancel(self):pass
class AdapterChecks(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.states={}
  for entity,state,attrs in [('cover.left','open',{'current_position':85,'last_run_success':True}),('cover.right','open',{'current_position':85,'last_run_success':True}),('sensor.target','85',{}),('sensor.lux','300',{}),('zone.home','1',{}),('person.owner','home',{}),('timer.override','idle',{}),('input_boolean.guest','off',{}),('sun.sun','above_horizon',{})]:self.states[entity]=State(entity,state,attrs)
  self.services=Services(self.states)
  def defer(coro):coro.close();return Deferred()
  options={'position_entity':'sensor.target','lux_entity':'sensor.lux','presence_entity':'zone.home','opening_presence_entity':'person.owner','manual_timer':'timer.override','pause_entities':['input_boolean.guest'],'start_time':'00:00:01','morning_time':'00:00:00','delta_time':3}
  hass=types.SimpleNamespace(states=self.states,services=self.services,config=types.SimpleNamespace(time_zone='UTC'),async_create_task=defer)
  c=types.SimpleNamespace(hass=hass,config_entry=types.SimpleNamespace(options=options,async_on_unload=lambda f:None),entities=['cover.left','cover.right'],control_toggle=True,security_toggle=False,manager=Manager(),wait_for_target={},target_call={},async_update_listeners=lambda:None)
  c._get_current_position=lambda e:self.states[e].attributes['current_position'];self.c=c;self.policy=Policy(c)
  self.sleep=patch('asyncio.sleep',new=AsyncMock());self.sleep.start()
 async def asyncTearDown(self):self.policy.close();self.sleep.stop()
 def positions(self):return [self.states[e].attributes['current_position'] for e in self.c.entities]
 async def test_manual_and_resume(self):
  await self.policy.manual_group(65);self.assertEqual(self.positions(),[65,65]);self.assertEqual(self.states['timer.override'].state,'active')
  await self.policy.resume();self.assertEqual(self.positions(),[85,85]);self.assertEqual(self.states['timer.override'].state,'idle')
 async def test_security_close_and_return(self):
  self.c.security_toggle=True;self.states['zone.home'].state='0';await self.policy.reconcile();self.assertEqual(self.positions(),[0,0])
  self.states['zone.home'].state='1';await self.policy.reconcile();self.assertEqual(self.positions(),[85,85])
 async def test_control_and_guest_pause(self):
  self.states['sensor.target'].state='15';self.c.control_toggle=False;await self.policy.reconcile();self.assertEqual(self.positions(),[85,85])
  self.c.control_toggle=True;self.states['input_boolean.guest'].state='on';await self.policy.reconcile();self.assertEqual(self.positions(),[85,85])
 async def test_manual_wins_over_security(self):
  await self.policy.manual_group(65);self.c.security_toggle=True;self.states['zone.home'].state='0';await self.policy.reconcile();self.assertEqual(self.positions(),[65,65])
 async def test_stop_reaches_both_motors(self):
  await self.policy.stop();stops=[c[2]['entity_id'] for c in self.services.calls if c[:2]==('cover','stop_cover')];self.assertEqual(stops,['cover.left','cover.right']);self.assertEqual(self.states['timer.override'].state,'active')
 async def test_unknown_occupancy_does_not_force_security_close(self):
  self.c.security_toggle=True;self.states['zone.home'].state='unavailable';await self.policy.reconcile();self.assertEqual(self.positions(),[85,85])
 async def test_closed_device_rounding_does_not_repeat_commands(self):
  self.c.security_toggle=True;self.states['zone.home'].state='0'
  for e,p in [('cover.left',1),('cover.right',2)]:self.states[e].state='closed';self.states[e].attributes.update(current_position=p,is_closed=True)
  await self.policy.reconcile();await self.policy.reconcile();self.assertFalse(any(c[0]=='cover' for c in self.services.calls))
  await self.policy.manual_group(0);self.assertFalse(any(c[0]=='cover' for c in self.services.calls))
 async def test_night_position_tolerance(self):
  self.states['sun.sun'].state='below_horizon'
  for e in self.c.entities:self.states[e].attributes['current_position']=16
  await self.policy.reconcile();self.assertFalse(any(c[0]=='cover' for c in self.services.calls))
if __name__=='__main__':unittest.main()
