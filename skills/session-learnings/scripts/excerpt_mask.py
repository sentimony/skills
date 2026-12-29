"""Offline excerpt masking. This heuristic cannot certify arbitrary prose."""
import re

MASK = "<redacted>"
LABEL = r"[A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?"
PEM = re.compile(r"(-----BEGIN (" + LABEL + r")-----).*?(?:(-----END \2-----)|\Z)", re.S)
END = re.compile(r"-----END " + LABEL + r"-----")
SHAPE = re.compile(
    r"""(?:gh[pousr]_|github_pat_|glpat-|\bsk-)[^\s'"]+"""
    r"|(?:AKIA|ASIA)[A-Z2-7]{16}|AIza[\w-]{35}|npm_[A-Za-z0-9]{36}"
    r"|xox[bp]-\d+-\d+-[\w-]{16,}|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}")
# Decode only the simple forms we can delimit. Anything more complicated
# loses the remainder of the fragment rather than guessing where it ends.
FIELD = re.compile(r"""(?<![\w-])([\w-]+)(?:\\?["'])?[ \t]*(?::=|=>|={2,3}|[:=])[ \t]*""")
CREDENTIAL = re.compile(
    r"(?:token|secret|password|passwd|passphrase|pass|pwd|credentials?|key|cookie|authorization)(?:$|[_-])", re.I)
SPECIAL = re.compile(
    r"""\bBearer\s+|--(?:token|password|passwd|secret|api-key|access-token)\s+"""
    r"""|(?<!\S)(?:-[A-Za-z]*?u[ \t]*|--user[= \t]+)(?P<quote>["']?)[^\s:'"]*:""", re.I)
SIGNED = re.compile(r"((?:[?&]|\\u0026)(?:amp;)?(?:t|code|sig|signature|X-(?:Amz|Goog)-(?:Signature|Credential))=)"
                    r"""([^\s&#'"]+)""", re.I)
URI = re.compile(r"""(?<![\w+.-])([a-z][\w+.-]*://)(\S+)""", re.I)
COOKIE = re.compile(r"""(\b(?:Set-)?Cookie[ \t]*:[ \t]*)([^\r\n]+)""", re.I)
AUTH = re.compile(r"""(\bAuthorization[ \t]*[:=][ \t]*)((?:Bearer|Basic)[ \t]+)?([^\r\n]*)""", re.I)
QUOTED = re.compile(r"""(\\?["'])([^\\'"\r\n]*?)\1(?=[\s,;:)}\]]|$)""")
BLOCK = re.compile(r"[^\r\n]*(?:\r?\n[ \t]+[^\r\n]*)*")
HEADER = re.compile(r"\b(?:Authorization|(?:Set-)?Cookie)[ \t]*[:=]", re.I)
PLAIN = re.compile(r"""[A-Za-z0-9_+./~%-]+=*(?=\s|,\s|$)""")


def _cookie(match):
    items = match[2].split(";")
    if '"' in match[2] or "'" in match[2]:
        return match[1] + MASK
    for i, item in enumerate(items):
        if i and item.strip().lower() in {"secure", "httponly", "path=/"}:
            continue
        name, sep, value = item.partition("=")
        # Only keep a simple name when there is an actual value after it.
        if sep and re.fullmatch(r"[ \t]*[\w.-]+", name) and value.strip("= \t"):
            items[i] = name + "=" + MASK
        else:
            items[i] = MASK
    return match[1] + ";".join(items)


def _auth(match):
    # Retain a trailing URL outside a simple quoted command header.
    suffix = re.fullmatch(r"""[^\s"']+(["']\s+https?://\S+)""", match[3])
    return match[1] + (match[2] or "") + MASK + (suffix[1] if suffix and match[2] else "")


def _userinfo(match):
    uri = match[2]
    if "@" not in uri:
        return match[0]
    authority = re.split(r"[/?#]", uri, maxsplit=1)[0]
    if "@" in authority and ":" not in authority.split("@", 1)[0] and uri.count("@") == 1:
        if match[1].lower() == "ssh://" and uri.startswith("git@"):
            return match[0]
        return match[1] + MASK + "@" + uri.split("@", 1)[1]
    if ":" not in uri and "@" not in authority:
        return match[0]
    if re.fullmatch(r"[\w.-]+:\d+/@[\w.-]+/[\w./-]+", uri):
        return match[0]
    simple = re.fullmatch(r"""([^\s:/@'"]*:)[\w.%+~=-]+(@[\w.-]+(?::\d+)?(?:[/?#].*)?)""", uri)
    if simple and uri.count("@") == 1:
        return match[1] + simple[1] + MASK + simple[2]
    return MASK


def _field_end(text, start, indent):
    """A sibling at the same indentation starts a separate field."""
    line = re.compile(r"[^\r\n]*")
    end = line.match(text, start).end()
    while end < len(text):
        more = re.compile(r"\r?\n([ \t]*)").match(text, end)
        if not more:
            return end
        following = line.match(text, more.end())
        # Empty lines and indentless sequences do not establish a boundary.
        if following[0] and len(more[1]) <= indent and not following[0].startswith("-"):
            return end
        end = following.end()
    return end


# Only resume after a complete value. A continuation operator, adjacent
# literal or escaped line makes the rest of this fragment ambiguous.
CONTINUATION = re.compile(
    r"""[ \t]*(?:\|\||&&|\?|(?:or|and|if|else)\b|[+%\\]|["'])"""
    r"""|[ \t]*(?:\r?\n[ \t]*)+(?:\|\||&&|\?|(?:or|and)\b|[+%*\\]|\.(?!\.?/)|/(?![\w.-])|["'])""")
NEXT_ASSIGNMENT = re.compile(r"(?:[A-Za-z_]\w*=[ \t]*[^=\s]|(?:Error|Warning|Traceback):[ \t])")
SHELL_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
SHELL_COMMAND = re.compile(r"[ \t]+(?:&&|\|\|)[ \t]+[A-Za-z_./][\w./-]*(?:\s|$)")
TRACE = re.compile(r"(?m)^\+[ \t]+")
HEADER_OPTION = re.compile(r"(?:-H|--header)[ \t]+")
LINE = re.compile(r"[^\r\n]*")
TRAILING_OPERATOR = re.compile(r"(?:\|\||&&|\?|\b(?:or|and|if|else)|[+.])\s*$")


def _closed(line):
    """Only resume after a complete single-line expression."""
    if (line.startswith((">", "|")) or "\\" in line or "<<" in line
            or "\x60" in line or TRAILING_OPERATOR.search(line)):
        return False
    rest = re.sub(r"""(?:'[^']*'|"[^"]*")""", "", line)
    return not any(c in rest for c in "\"'") and all(
        rest.count(left) <= rest.count(right) for left, right in ("()", "[]", "{}"))


def _values(text, pattern, named=False):
    parts, cursor = [], 0
    curl = None if named else re.search(r"\bcurl\b", text)
    traces = {m.end() for m in TRACE.finditer(text)} if named else set()
    headers = {m.end() for m in HEADER_OPTION.finditer(text)} if named else set()
    line_end = -1
    field_line_end = -1
    for match in pattern.finditer(text):
        if match.start() < cursor:
            continue
        if named:
            name = match[1]
            if not CREDENTIAL.search(name) or name.lower() == "hotkey":
                continue
            if COOKIE.match(text, match.start()) or AUTH.match(text, match.start()):
                continue
        start = match.end()
        if named and match[0].rstrip().endswith("=="):
            if re.compile(r"[A-Za-z_]\w*(?:[):]|[ \t]*(?:\r?\n|$))").match(text, start):
                continue
        if not named and match["quote"] is not None:
            if curl is None or curl.end() > match.start():
                continue
        if not named and text.startswith(MASK, start) and match[0].lower().startswith("bearer"):
            continue
        if not named and match.start() and match[0].lower().startswith("bearer"):
            literal = QUOTED.match(text, match.start() - 1)
            # Only a complete literal at a structural boundary is safe to resume.
            if (literal and re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", text[start:literal.end(2)])
                    and re.compile(r"[ \t]*(?:[,;)}\]]|\r?\n|$)").match(text, literal.end())
                    and not CONTINUATION.match(text, literal.end())):
                parts.extend((text[cursor:start], MASK))
                cursor = literal.end(2)
                continue
            if literal:
                return "".join(parts) + text[cursor:start] + MASK
        if not named and match["quote"]:
            # The opening quote belongs to the user:password pair.
            tail = text.find(match["quote"], start)
            if tail < 0 or text[tail + 1:tail + 2].strip() or "\\" in text[start:tail]:
                return MASK
            end = tail
        else:
            if named and name in ("PWD", "OLDPWD") and text.startswith("/", start):
                continue
            if start == len(text):
                continue
            if named and match[0].rstrip().endswith(":"):
                if start > field_line_end:
                    field_line_end = LINE.match(text, start).end()
                    line_start = text.rfind("\n", 0, start) + 1
                    indent = re.compile(r"[ \t]*").match(text, line_start).end() - line_start
                    block_end = _field_end(text, start, indent)
                if block_end > field_line_end:
                    block = text[start:block_end].strip()
                    if block and not QUOTED.fullmatch(block):
                        parts.extend((text[cursor:start], MASK))
                        cursor = block_end
                        continue
            if text[start] in "\r\n":
                following = re.compile(r"\s*").match(text, start).end()
                if match[0].rstrip().endswith("=") and NEXT_ASSIGNMENT.match(text, following):
                    continue
                start = following
            # A shell quote can surround the entire header, including its name.
            if named and match.start() and text[match.start() - 1] in "\"'" and ":" in match[0]:
                delimiter = text[match.start() - 1]
                tail = text.find(delimiter, start)
                if (tail > start and not text[tail + 1:tail + 2].strip()
                        and not re.search(r"""[\\'"\r\n]""", text[start:tail])
                        and match.start() - 1 in headers):
                    parts.extend((text[cursor:start], MASK))
                    cursor = tail
                    continue
            quoted = QUOTED.match(text, start)
            plain = PLAIN.match(text, start)
            value = quoted or plain
            if value:
                assignment = named and SHELL_ASSIGNMENT.fullmatch(match[0])
                command = (assignment or match[0].startswith("--")) and SHELL_COMMAND.match(text, value.end())
                trace = assignment and match.start() in traces
                if match[0].startswith("--") and re.compile(r"[ \t]+\\\r?\n").match(text, value.end()):
                    command = True
                if not command and not trace and CONTINUATION.match(text, value.end()):
                    return "".join(parts) + text[cursor:start] + MASK
                # Do not interpret arbitrary expression syntax after a first operand.
                if named and "=" in match[0] and not command:
                    if value.end() > line_end:
                        line_end = LINE.match(text, value.end()).end()
                        last_special = max(text.rfind(c, value.end(), line_end) for c in "'\"(\x60")
                    if (re.compile(r"[ \t]+[^ \t\r\n]").match(text, value.end())
                            and (not assignment or last_special >= value.end())):
                        plain = quoted = None
            if value and command:
                start, end = quoted.span(2) if quoted else plain.span()
            elif quoted and named and match[0].rstrip().endswith("=="):
                start, end = quoted.span(2)
            elif quoted and not re.compile(r"\s*[:=+\\.]").match(text, quoted.end()):
                if not quoted[2]:
                    continue
                start, end = quoted.span(2)
            elif plain and not re.compile(r"[ \t]+[:=+\\]").match(text, plain.end()):
                if named and match[0].rstrip().endswith(":"):
                    end = _field_end(text, start, indent) if start > field_line_end else block_end
                    if text[start:end].strip() == "null":
                        continue
                elif plain[0] == "null":
                    continue
                else:
                    end = plain.end()
            else:
                # Omit a self-contained line. A quote, continuation or open
                # container makes the rest of the fragment ambiguous.
                line = re.compile(r"[^\r\n]+").match(text, start)
                if line and _closed(line[0]) and not CONTINUATION.match(text, line.end()):
                    parts.extend((text[cursor:start], MASK))
                    cursor = line.end()
                    continue
                if text[start:start + 1] in ('"', "'"):
                    start += 1
                return "".join(parts) + text[cursor:start] + MASK
        parts.extend((text[cursor:start], MASK))
        cursor = end
    return "".join(parts) + text[cursor:]


def redact(text):
    if re.search(r"""\\{2,}["']""", text):
        if any(CREDENTIAL.search(m[1]) for m in FIELD.finditer(text.replace("\\", ""))):
            return MASK
    parts, cursor = [], 0
    for block in PEM.finditer(text):
        if END.search(text, cursor, block.start()):
            return MASK
        parts.append(text[cursor:block.start()] + block[1] + " " + MASK)
        if block[3]:
            parts.append(" " + block[3])
        cursor = block.end()
    if END.search(text, cursor):
        return MASK
    text = "".join(parts) + text[cursor:]
    # Folded headers form a single value even across multiple lines.
    parts, cursor = [], 0
    for header in HEADER.finditer(text):
        if header.start() < cursor:
            continue
        block = BLOCK.match(text, header.end())
        if block.end() < len(text) and block[0].strip().lower() in {"", "bearer", "basic", "token", "digest"}:
            following = re.compile(r"\s*").match(text, block.end()).end()
            parts.extend((text[cursor:header.end()], MASK))
            cursor = BLOCK.match(text, following).end()
        elif "\n" in block[0]:
            parts.extend((text[cursor:header.end()], MASK))
            cursor = block.end()
    text = "".join(parts) + text[cursor:]
    text = COOKIE.sub(_cookie, text)
    text = AUTH.sub(_auth, text)
    text = SIGNED.sub(lambda m: m[0] if m[2].isdigit() and len(m[2]) <= 3 else m[1] + MASK, text)
    text = URI.sub(_userinfo, text)
    text = _values(text, SPECIAL)
    text = _values(text, FIELD, named=True)
    return SHAPE.sub(MASK, text)
