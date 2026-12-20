"""Isolated, bounded cloud evidence for the synthetic demo-landfill header only."""
from contextlib import closing
from datetime import datetime, timezone
import re
import sqlite3
import time


class HeaderReplay:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS samples(
                run TEXT PRIMARY KEY, started INTEGER, initial INTEGER,
                received INTEGER, final INTEGER, elapsed INTEGER)""")

    def receive(self, event):
        if event == {'probe': True}:
            return 200, {'ready': True}
        if not isinstance(event, dict) or set(event) != {'run', 'reading'}:
            return 422, {}
        run, row = event['run'], event['reading']
        if not isinstance(run, str) or not re.fullmatch('[0-9a-f]{24}', run) or not isinstance(row, dict):
            return 422, {}
        alarm = row.get('simulated_alarm')
        if (row.get('synthetic') is not True or type(alarm) is not bool or
                row.get('asset') != 'header' or row.get('sensor') != 'header-pressure_gauge_pa' or
                row.get('field') != 'pressure_gauge_pa' or row.get('unit') != 'Pa gauge' or
                row.get('value') != (-180 if alarm else -300) or
                row.get('at') != ('2026-01-01T00:01:00Z' if alarm else '2026-01-01T00:00:00Z')):
            return 422, {}
        now = int(time.time())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM samples WHERE started < ?', (now-86400,))
            prior = db.execute('SELECT started,final FROM samples WHERE run=?', (run,)).fetchone()
            if prior and (not alarm or prior[1] is not None):
                return 200, {'run': run, 'status': 'duplicate'}
            if alarm:
                if not prior or now-prior[0] > 300:
                    return 409, {'error': 'matching baseline required'}
                elapsed = (datetime.fromisoformat(row['at']) -
                           datetime.fromisoformat('2026-01-01T00:00:00Z')).total_seconds()
                db.execute('UPDATE samples SET received=?,final=?,elapsed=? WHERE run=?',
                           (now, row['value'], elapsed, run))
            else:
                if db.execute('SELECT COUNT(*) FROM samples').fetchone()[0] >= 500:
                    return 429, {}
                db.execute('INSERT INTO samples(run,started,initial) VALUES(?,?,?)',
                           (run, now, row['value']))
        return 201, {'status': 'alarm' if alarm else 'normal', 'run': run}

    def latest(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            row = db.execute('''SELECT run,initial,final,elapsed,received FROM samples
                WHERE received >= ? ORDER BY received DESC, rowid DESC LIMIT 1''',
                (int(time.time())-86400,)).fetchone()
        if not row:
            return {'event': None}
        run, initial, final, elapsed, received = row
        delta = final - initial
        return {'event': dict(run=run, synthetic=True, facility='demo-landfill',
            asset='header', incident='case-1', owner='demo-gas-A', sectors=['A', 'B'],
            initialPa=initial, finalPa=final, deltaPa=delta, seconds=elapsed,
            ratePaPerS=delta/elapsed, receivedAt=datetime.fromtimestamp(received, timezone.utc).isoformat())}
