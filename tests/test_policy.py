"""Behavior checks for the policy that will control the real curtains."""
import importlib.util,sys,unittest,datetime
from pathlib import Path
p=Path(__file__).resolve().parents[1]/'custom_components/adaptive_cover/curtain_core.py'
spec=importlib.util.spec_from_file_location('curtain_core',p);core=importlib.util.module_from_spec(spec);sys.modules[spec.name]=core;spec.loader.exec_module(core)

class PolicyChecks(unittest.TestCase):
    def choose(self,**kw):
        state=dict(clock=datetime.time(14),sun='above_horizon',position=85,daylight_target=40,daylight_age=600,lux_valid=True,opening_presence=True,security=False,occupancy=True,paused=False)
        state.update(kw);return core.decide(**state)
    def test_glare_and_clouds(self):
        self.assertEqual(self.choose().target,40)
        self.assertEqual(self.choose(position=15,daylight_target=85).target,85)
    def test_sustained_light(self):
        self.assertIsNone(self.choose(daylight_age=59).target)
        self.assertEqual(self.choose(daylight_age=60).target,40)
        self.assertIsNone(self.choose(position=15,daylight_target=85,daylight_age=299).target)
        self.assertEqual(self.choose(position=15,daylight_target=85,daylight_age=300).target,85)
    def test_missing_and_invalid_sources(self):
        self.assertIsNone(self.choose(lux_valid=False).target)
        self.assertIsNone(self.choose(daylight_target=None).target)
        self.assertIsNone(self.choose(daylight_target=101).target)
    def test_security_closes_only_when_empty(self):
        self.assertEqual(self.choose(security=True,occupancy=False).target,0)
        self.assertEqual(self.choose(security=True,occupancy=True).target,40)
        self.assertEqual(self.choose(security=True,occupancy=None).target,40)
    def test_security_works_at_night(self):
        d=self.choose(clock=datetime.time(23),sun='below_horizon',security=True,occupancy=False)
        self.assertEqual(d.target,0);self.assertTrue(d.immediate)
    def test_pauses_win_over_security(self):
        self.assertIsNone(self.choose(security=True,occupancy=False,paused=True).target)
    def test_morning_and_sleep(self):
        self.assertEqual(self.choose(clock=datetime.time(8,10)).target,10)
        self.assertIsNone(self.choose(clock=datetime.time(7)).target)
        self.assertEqual(self.choose(clock=datetime.time(9)).target,40)
    def test_night_never_opens_closed_curtains(self):
        self.assertEqual(self.choose(sun='below_horizon').target,15)
        self.assertIsNone(self.choose(sun='below_horizon',position=10).target)
        self.assertIsNone(self.choose(sun='below_horizon',position=0).target)
    def test_absence_does_not_open(self):
        self.assertIsNone(self.choose(position=15,daylight_target=85,opening_presence=False).target)
        self.assertEqual(self.choose(opening_presence=False).target,40)

if __name__=='__main__':unittest.main()
