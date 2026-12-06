"""A deliberately small, fail-closed YAML reader."""
import datetime
import math
import re
from dataclasses import dataclass


@dataclass
class Scalar:
    kind: str
    value: object
    raw: str
    quoted: bool
    line: int


class ParseError(Exception):
    def __init__(self, check, message):
        self.check = check
        super().__init__(message)


def scalar(s, line):
    raw = s
    if not s:
        return Scalar('null', None, raw, False, line)
    if s[0] in "'\"":
        quote = s[0]
        out = ''
        i = 1
        while i < len(s):
            c = s[i]
            if c == quote:
                if quote == "'" and i + 1 < len(s) and s[i + 1] == "'":
                    out += "'"; i += 2; continue
                if s[i + 1:].strip():
                    raise ParseError('yaml-syntax', 'trailing tokens after quoted scalar')
                return Scalar('str', out, raw, True, line)
            if c == '\\' and quote == '"':
                i += 1
                escapes = {'"': '"', '\\': '\\', 'n': '\n', 'r': '\r', 't': '\t', '/': '/'}
                if i >= len(s) or s[i] not in escapes:
                    raise ParseError('yaml-syntax', 'invalid quoted escape')
                c = escapes[s[i]]
            out += c; i += 1
        raise ParseError('yaml-syntax', 'unclosed quote')
    if not re.match(r'[A-Za-z0-9_./+~(\-]', s) or s == '-' or s.startswith('- '):
        raise ParseError('unsupported-yaml', 'unsupported scalar')
    if any(ord(c) < 32 or ord(c) > 126 or c in '{}[]`' for c in s) or ': ' in s or s.endswith(':'):
        raise ParseError('unsupported-yaml', 'unsupported scalar')
    if s in ('true', 'false'):
        return Scalar('bool', s == 'true', raw, False, line)
    if s == 'null':
        return Scalar('null', None, raw, False, line)
    if re.fullmatch(r'[+-]?(?:0|[1-9][0-9]*)', s):
        digits = s.lstrip('+-')
        n = 0
        for start in range(0, len(digits), 9):
            chunk = digits[start:start + 9]
            n = n * (10 ** len(chunk)) + int(chunk)
        return Scalar('int', -n if s.startswith('-') else n, raw, False, line)
    if re.fullmatch(r'[+-]?(?:(?:0|[1-9][0-9]*)\.[0-9]+(?:[eE][+-]?[0-9]+)?|(?:0|[1-9][0-9]*)[eE][+-]?[0-9]+)', s):
        n = float(s)
        if math.isfinite(n):
            return Scalar('float', n, raw, False, line)
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', s):
        try:
            datetime.date.fromisoformat(s)
            return Scalar('date', s, raw, False, line)
        except ValueError:
            pass
    return Scalar('str', s, raw, False, line)


def uncomment(s):
    quote = None; i = 0; token_start = True; flow = False
    while i < len(s):
        c = s[i]
        if quote == '"' and c == '\\':
            i += 2; continue
        if quote == "'" and c == "'" and i + 1 < len(s) and s[i + 1] == "'":
            i += 2; continue
        if quote:
            if c == quote: quote = None
        elif c in "'\"" and token_start:
            quote = c; token_start = False
        if c == '#' and quote is None and (i == 0 or s[i - 1] == ' '):
            return s[:i].rstrip()
        if quote is None:
            if c == '[' and token_start: flow = True; token_start = True
            elif flow and c == ',': token_start = True
            elif not flow and c == ':' and (i + 1 == len(s) or s[i + 1] == ' '): token_start = True
            elif c == '-' and token_start and i + 1 < len(s) and s[i + 1] == ' ': pass
            elif c != ' ': token_start = False
        i += 1
    return s.rstrip()


def value(s, line):
    if not s.startswith('['):
        return scalar(s, line)
    quote = None; start = 1; items = []; i = 1
    while i < len(s):
        c = s[i]
        if quote == '"' and c == '\\': i += 2; continue
        if quote == "'" and c == "'" and i + 1 < len(s) and s[i + 1] == "'": i += 2; continue
        if c in "'\"" and (quote == c or (quote is None and not s[start:i].strip())):
            if quote == c: quote = None
            elif quote is None: quote = c
        elif quote is None:
            if c in '[{}`': raise ParseError('unsupported-yaml', 'nested flow collection')
            if c in ',]':
                part = s[start:i].strip()
                if not part and (items or c == ','): raise ParseError('yaml-syntax', 'empty flow item')
                if part: items.append(scalar(part, line))
                if c == ']':
                    if s[i + 1:].strip(): raise ParseError('yaml-syntax', 'trailing tokens after flow list')
                    return items
                start = i + 1
        i += 1
    if quote: raise ParseError('yaml-syntax', 'unclosed quote')
    raise ParseError('unsupported-yaml', 'multiline flow list')


def mapping_pair(s, line):
    match = re.match(r'''((?:[A-Za-z0-9_.-]+)|(?:'(?:[^']|'')*')|(?:"(?:[^"\\]|\\.)*")):(?: |$)''', s)
    if not match:
        if s.startswith(("'", '"')):
            # Validate the quoted key before treating the line as unsupported.
            scalar(s, line)
        if re.match(r'[^:]+:(?: |$)', s): raise ParseError('unsupported-yaml', 'unsupported mapping key')
        return None
    key = match.group(1)
    quoted = key.startswith(('"', "'"))
    if quoted: key = scalar(key, line).value
    if key == '<<' and not quoted: raise ParseError('unsupported-yaml', 'merge key is unsupported')
    return key, s[match.end():].strip()


def parse(text):
    lines = []
    for number, line in enumerate(text.replace('\r\n', '\n').replace('\r', '\n').split('\n'), 1):
        if '\t' in line[:len(line) - len(line.lstrip(' \t'))]: raise ParseError('yaml-syntax', 'tab indentation')
        clean = uncomment(line)
        if not clean.strip(): continue
        indent = len(clean) - len(clean.lstrip(' ')); content = clean[indent:]
        if content in ('---', '...') or content.startswith(('&', '*', '!', '|', '>', '?', '%', '@', '`', '{')):
            raise ParseError('unsupported-yaml', 'unsupported YAML construct')
        lines.append((indent, content, number))
    duplicates = []
    if not lines: return None, duplicates
    def is_seq_line(text_line):
        return text_line == '-' or text_line.startswith(('- ', '-\t'))
    def block(pos, indent, indentless=False):
        seq = is_seq_line(lines[pos][1])
        obj = [] if seq else {}
        while pos < len(lines) and lines[pos][0] == indent:
            _, s, n = lines[pos]
            is_seq = is_seq_line(s)
            if is_seq != seq:
                if indentless and seq and not is_seq: break
                raise ParseError('yaml-syntax', 'mixed mapping and sequence')
            if seq:
                after_dash = s[1:]
                rest = after_dash.lstrip(' ')
                if rest.startswith('\t'): raise ParseError('yaml-syntax', 'tab indentation')
                pos += 1
                if rest.startswith('-\t'): raise ParseError('yaml-syntax', 'tab indentation')
                if rest.startswith('- '): raise ParseError('unsupported-yaml', 'compact nested sequence')
                pair = mapping_pair(rest, n) if rest else None
                if pair:
                    # Preserve the actual mapping-key column for compact block mappings.
                    key_indent = indent + 1 + (len(after_dash) - len(rest))
                    lines.insert(pos, (key_indent, rest, n))
                    child, pos = block(pos, key_indent); obj.append(child)
                elif rest: obj.append(value(rest, n))
                elif pos < len(lines) and lines[pos][0] > indent:
                    child, pos = block(pos, lines[pos][0]); obj.append(child)
                else: obj.append(scalar('', n))
            else:
                pair = mapping_pair(s, n)
                if pair is None:
                    if not obj:
                        pos += 1
                        return value(s, n), pos
                    raise ParseError('yaml-syntax', 'expected mapping')
                key, rest = pair; pos += 1
                if rest: item = value(rest, n)
                elif pos < len(lines) and (lines[pos][0] > indent or (lines[pos][0] == indent and is_seq_line(lines[pos][1]))):
                    item, pos = block(pos, lines[pos][0], lines[pos][0] == indent)
                else: item = scalar('', n)
                if key in obj: duplicates.append(key)
                else: obj[key] = item
            if pos < len(lines) and lines[pos][0] > indent: raise ParseError('yaml-syntax', 'unexpected indentation')
        return obj, pos
    result, end = block(0, lines[0][0])
    if end != len(lines): raise ParseError('yaml-syntax', 'inconsistent indentation')
    return result, duplicates
