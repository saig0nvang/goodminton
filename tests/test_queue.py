import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from app import config, main
from app.config import AppConfig, Target, pending_dates


def day(n: int) -> str:
    return (datetime.now(main.VN_TZ).date() + timedelta(days=n)).isoformat()


class TargetQueueTests(unittest.TestCase):
    def test_old_single_date_config_becomes_queue(self):
        self.assertEqual(Target(date='2030-01-02').dates, ['2030-01-02'])

    def test_override_replaces_only_its_own_fields(self):
        t = Target(want_hours=['18:00'], area_names=['Tonkin'], court_codes=['CL06'],
                   dates=['2030-01-02', '2030-01-03'],
                   overrides={'2030-01-03': {'want_hours': ['08:00']}})
        shared, own = t.for_date('2030-01-02'), t.for_date('2030-01-03')
        self.assertEqual((shared.want_hours, shared.area_names), (['18:00'], ['Tonkin']))
        self.assertEqual((own.want_hours, own.area_names), (['08:00'], ['Tonkin']))
        self.assertEqual((own.date, own.court_codes), ('2030-01-03', ['CL06']))

    def test_pending_dates_drops_past_today_invalid_and_duplicates(self):
        now = datetime(2030, 1, 2, 9, 0, tzinfo=main.VN_TZ)
        self.assertEqual(
            pending_dates(['2030-01-04', '2030-01-02', 'x', '2030-01-01', '2030-01-03', '2030-01-04'], now),
            ['2030-01-03', '2030-01-04'],
        )


class QueueSessionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.patches = [
            patch.object(config, 'CONFIG_PATH', root / 'config.json'),
            patch.object(main, 'RESULT_PATH', root / 'last-run.json'),
            patch.object(main, 'LOG_FILE', os.devnull),
            patch.object(main, '_last_result', None),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def save(self, **target):
        cfg = AppConfig(account=config.Account('0900000000', 'encrypted-placeholder'),
                        target=Target(**target))
        cfg.sniper.auto_schedule = False
        cfg.save()
        return cfg

    def test_apply_schedule_targets_earliest_pending_day(self):
        cfg = self.save(want_hours=['18:00'], dates=[day(3), day(-1), day(2)],
                        overrides={day(-1): {'want_hours': ['06:00']}, day(3): {'want_hours': ['08:00']}})
        main._apply_schedule(cfg)
        self.assertEqual(cfg.target.dates, [day(2), day(3)])
        self.assertEqual(cfg.target.date, day(2))
        self.assertEqual(list(cfg.target.overrides), [day(3)])
        fire = datetime.fromisoformat(cfg.sniper.fire_at_iso)
        self.assertEqual(fire.date(), date.fromisoformat(day(1)))

    async def test_start_rejects_day_whose_override_has_no_hours(self):
        self.save(want_hours=['18:00'], dates=[day(2), day(3)], overrides={day(3): {'want_hours': []}})
        response = await main.start()
        self.assertEqual(response.status_code, 400)
        self.assertIn(day(3), json.loads(response.body)['error'])

    async def test_session_runs_each_day_in_order_and_empties_queue(self):
        cfg = self.save(want_hours=['18:00'], area_names=['Tonkin'], dates=[day(3), day(2)],
                        overrides={day(3): {'want_hours': ['08:00']}})
        cfg.sniper.armed = True
        cfg.save()
        seen = []

        async def fake_run_one(cfg, target, left):
            seen.append((target.date, target.want_hours, left))
            outcome = 'failed' if target.date == day(2) else 'success'
            main._store_result(outcome, 'test', target)

        with patch.object(main, '_run_one', fake_run_one):
            await main._run_session(AppConfig.load())

        self.assertEqual(seen, [(day(2), ['18:00'], 2), (day(3), ['08:00'], 1)])
        after = AppConfig.load()
        self.assertEqual((after.target.dates, after.target.overrides, after.sniper.armed), ([], {}, False))
        by_date = main._last_result['by_date']
        self.assertEqual((by_date[day(2)]['state'], by_date[day(3)]['state']), ('failed', 'success'))

    def test_cancelled_booking_no_longer_reported_as_booked(self):
        booked = Target(date=day(1), want_hours=['10:00'], area_names=['Tonkin'])
        main._store_result('success', 'ĐẶT ĐƯỢC', booked, 777)
        main._store_result('success', 'ĐẶT ĐƯỢC', Target(date=day(2), want_hours=['18:00']), 888)
        main._mark_returned(777, 42)     # hủy sân của lượt cũ, không phải lượt mới nhất
        saved = json.loads(main.RESULT_PATH.read_text(encoding='utf-8'))
        self.assertEqual(saved['by_date'][day(1)]['state'], 'cancelled')
        self.assertTrue(saved['by_date'][day(1)]['returned'])
        self.assertEqual(saved['by_date'][day(1)]['hours'], ['10:00'])
        self.assertEqual(saved['by_date'][day(2)]['state'], 'success')
        self.assertTrue(saved['returned'])


if __name__ == '__main__':
    unittest.main()
