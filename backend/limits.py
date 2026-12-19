"""Resource envelope for the local v1 service, independent of the transport."""
import json
import math

MAX_BODY_BYTES = 65536
MAX_DEPTH = 16
MAX_STRING = 1024
MAX_ITEMS = 64
MAX_NODES = 1024
MAX_INTEGER = 2**63 - 1
MAX_RECORD_BYTES = 8192
MAX_RUN_BYTES = 4 * 1024 * 1024


class CapacityError(RuntimeError):
    pass


class AuditError(RuntimeError):
    pass


def encoded_size(value):
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode())


def within_limits(payload):
    # Also covers in-process calls. Never recursively descend an unchecked object.
    pending = [(payload, 0)]
    count = 0
    while pending:
        value, level = pending.pop()
        count += 1
        if count > MAX_NODES:
            return False
        if type(value) in (dict, list):
            if level >= MAX_DEPTH or len(value) > MAX_ITEMS:
                return False
            if isinstance(value, dict):
                if any(type(k) is not str or len(k) > 64 for k in value):
                    return False
                value = value.values()
            pending.extend((v, level + 1) for v in value)
        elif type(value) is str:
            if len(value) > MAX_STRING:
                return False
        elif type(value) is int:
            if abs(value) > MAX_INTEGER:
                return False
        elif type(value) is float:
            if not math.isfinite(value):
                return False
        elif value is not None and type(value) is not bool:
            return False
    try:
        return encoded_size(payload) <= MAX_BODY_BYTES
    except (ValueError, UnicodeError):
        return False


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError('duplicate key')
    return result


def decode_object(raw):
    if len(raw) > MAX_BODY_BYTES:
        raise ValueError('body limit')
    depth = 0
    quoted = escaped = False
    for byte in raw:
        if quoted:
            if escaped:
                escaped = False
            elif byte == 92:
                escaped = True
            elif byte == 34:
                quoted = False
        elif byte == 34:
            quoted = True
        elif byte in (91, 123):
            depth += 1
            if depth > MAX_DEPTH:
                raise ValueError('depth limit')
        elif byte in (93, 125):
            depth -= 1
            if depth < 0:
                raise ValueError('invalid nesting')
    data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    if not isinstance(data, dict) or not within_limits(data):
        raise ValueError('invalid request object')
    return data
