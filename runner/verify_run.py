"""Read the game's event log and time an unbroken vanilla-logic Gate A1 run."""
import argparse
import csv
from pathlib import Path


def result(path, seed=None):
    with path.open(encoding='ascii', newline='') as f:
        data = list(csv.DictReader(f, delimiter='\t'))
    if not data or any(None in row or any(v is None for v in row.values()) for row in data):
        raise ValueError('Missing or incomplete event log')
    if data[0]['event'] != 'start' or data[0]['value'] != 'start' or data[0]['wall_ms'] != '0':
        raise ValueError('Missing first controllable frame in start room')
    actual_seed = data[0]['seed']
    if not actual_seed or (seed is not None and seed != actual_seed):
        raise ValueError('Unexpected seed')
    previous = 0
    rooms = []
    for row in data[1:-1]:
        ms = int(row['wall_ms'])
        if row['event'] != 'room' or row['seed'] != actual_seed or ms < previous:
            raise ValueError('Run interrupted or invalid')
        rooms.append(row['value']); previous = ms
    end = data[-1]
    if end['event'] != 'finish' or end['value'] != 'A1' or end['seed'] != actual_seed:
        raise ValueError('No verified A1 finish')
    ms = int(end['wall_ms'])
    if ms <= 0 or ms < previous or not rooms or rooms[-1] != 'gatea':
        raise ValueError('Missing surface approach or invalid elapsed time')
    return actual_seed, ms

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('log', type=Path); p.add_argument('--seed'); a = p.parse_args()
    try:
        seed, ms = result(a.log, a.seed)
    except (KeyError, ValueError, OSError) as exc:
        p.exit(1, f'{exc}\n')
    print(f'{seed}   Gate A1   {ms//60000}:{(ms//1000)%60:02d}.{ms%1000:03d}   under 8:00 = {ms<480000}')
