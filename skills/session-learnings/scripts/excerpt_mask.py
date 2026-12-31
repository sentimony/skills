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
    # In prose "token" can label the following credential. Keep ordinary conjunctions.
    r"""\bBearer\s+(?:token\s+(?!(?:if|and|or)\b)(?=\S))?"""
    r"""|--(?:token|password|passwd|secret|api-key|access-token)\s+"""
    r"""|(?<!\S)(?:-[A-Za-z]*?u[ \t]*|--user[= \t]+)(?P<quote>["']?)(?P<user>[^\s:'"]*):""", re.I)
SIGNED = re.compile(r"((?:[?&]|\\u0026)(?:amp;)?(?:t|code|sig|signature|X-(?:Amz|Goog)-(?:Signature|Credential))=)"
                    r"""([^\s&'"]*)""", re.I)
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


def _mask_user(user, password):
    # Tokens are sometimes passed as usernames with a dummy password.
    return (not password or password.lower() == "x-oauth-basic"
            or not re.fullmatch(r"[A-Za-z_][\w.-]{0,14}", user))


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
    simple = re.fullmatch(r"""([^\s:/@'"]*):([\w.%+~=-]*)(@[\w.-]+(?::\d+)?(?:[/?#].*)?)""", uri)
    if simple and uri.count("@") == 1:
        user = MASK if _mask_user(simple[1], simple[2]) else simple[1]
        return match[1] + user + ":" + MASK + simple[3]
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
ASSIGNMENT_AFTER_SPACE = re.compile(r"[ \t]+[A-Za-z_]\w*=")
SHELL_COMMAND = re.compile(r"[ \t]+(?:&&|\|\|)[ \t]+[A-Za-z_./][\w./-]*(?:\s|$)")
TRACE = re.compile(r"(?m)^\+[ \t]+")
HEADER_OPTION = re.compile(r"(?:-H|--header)[ \t]+")
LINE = re.compile(r"[^\r\n]*")
TRAILING_OPERATOR = re.compile(r"(?:\|\||&&|\?|\b(?:or|and|if|else)|[+.])\Z")


def _closed(line):
    """Only resume after a complete single-line expression."""
    if (line.startswith((">", "|")) or "\\" in line or "<<" in line
            or "\x60" in line or TRAILING_OPERATOR.search(line.rstrip())):
        return False
    rest = re.sub(r"""(?:'[^']*'|"[^"]*")""", "", line)
    return not any(c in rest for c in "\"'") and all(
        rest.count(left) <= rest.count(right) for left, right in ("()", "[]", "{}"))


# Resume only after recognizing the whole URL or quoted form, including
# any later parameters. A whitespace boundary is valid only for a bare URL.
PARAM_CONTAINER = re.compile(
    r"""(?<!\w)(?P<quote>["'])(?P<body>[^'"\r\n\\]*) (?P=quote)"""
    r"""|(?<![\w+."'\\-])(?P<bare>(?:[a-z][\w+.-]*://|[\w.-]+:\d+/|/)[^\s'"]+)""", re.I | re.X)


def _parameter_checker(text):
    containers = iter(PARAM_CONTAINER.finditer(text))
    current = next(containers, None)

    def accepts(start, end):
        nonlocal current
        while current and current.end() <= start:
            current = next(containers, None)
        # A format placeholder can move the actual credential outside
        # the URL. Only a plain literal is eligible for resuming output.
        raw = text[start:end]
        if (re.search(r"%(?![a-fA-F0-9]{2})|[{}\\]", raw)
                or ("$" in raw and not re.fullmatch(r"\$[A-Za-z_]\w*", raw))):
            return False
        if not current or current.start() > start:
            return end == len(text)
        if current["bare"]:
            return end <= current.end() and (current.end() == len(text) or text[current.end()].isspace())
        request_tail = re.compile(r" HTTP/\d(?:\.\d)?").fullmatch(text, end, current.end("body"))
        if end > current.end("body") or (end < current.end("body") and text[end] != "&" and not request_tail):
            return False
        tail = current.end()
        if re.compile(r"[ \t]*\.").match(text, tail):
            return False
        if SHELL_COMMAND.match(text, tail):
            return True
        return (bool(re.compile(r"[\s,;)}\]]|$").match(text, tail))
                and not CONTINUATION.match(text, tail))

    return accepts


def _signed(text):
    parts, cursor = [], 0
    accepts = _parameter_checker(text)
    for param in SIGNED.finditer(text):
        if re.fullmatch(r"\d{1,3}", param[2]) or (param[1].endswith("t=") and re.fullmatch(r"\d{1,3}s", param[2])):
            continue
        if not param[2] and accepts(param.start(2), param.end()):
            continue
        parts.extend((text[cursor:param.start(2)], MASK))
        cursor = param.end()
        if not accepts(param.start(2), cursor):
            return "".join(parts)
    return "".join(parts) + text[cursor:]


def _values(text, pattern, named=False, shell=False):
    parts, cursor = [], 0
    words = _shell_assignments(text) if shell and named else {}
    curl = None if named else re.search(r"\bcurl\b", text)
    traces = {m.end() for m in TRACE.finditer(text)} if named else set()
    headers = {m.end() for m in HEADER_OPTION.finditer(text)} if named else set()
    line_end = -1
    field_line_end = -1
    accepts = _parameter_checker(text) if named else None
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
        if named and name in ("PWD", "OLDPWD") and text.startswith("/", start):
            continue
        if named and match.start() and text[match.start() - 1] in "?&" and match[0].endswith("="):
            param = re.compile(r"""[^\s&'"\\]+(?=[\s&'"]|$)""").match(text, start)
            if param:
                if not accepts(start, param.end()):
                    return "".join(parts) + text[cursor:start] + MASK
                parts.extend((text[cursor:start], MASK))
                cursor = param.end()
                continue
        if start in words and text[start:words[start]] not in ("null", '""', "''"):
            if re.search(r"%(?![a-fA-F0-9]{2})", text[start:words[start]]):
                return "".join(parts) + text[cursor:start] + MASK
            literal = QUOTED.fullmatch(text, start, words[start])
            left, right = literal.span(2) if literal else (start, words[start])
            parts.extend((text[cursor:left], MASK))
            cursor = right
            continue
        if named and match[0].rstrip().endswith("=="):
            if re.compile(r"[A-Za-z_]\w*(?:[):]|[ \t]*(?:\r?\n|$))").match(text, start):
                continue
        if not named and match["quote"] is not None:
            if curl is None or curl.end() > match.start():
                continue
            password = re.compile(r"""[^\s'"]*""").match(text, start)[0]
            if _mask_user(match["user"], password):
                parts.extend((text[cursor:match.start("user")], MASK))
                cursor = match.end("user")
                if not password and not match["quote"]:
                    parts.extend((":", MASK))
                    cursor = start
                    continue
        if shell and not named and not match["quote"]:
            variable = re.compile(r"\$[A-Za-z_]\w*(?=\s|;|$)").match(text, start)
            if variable:
                parts.extend((text[cursor:start], MASK))
                cursor = variable.end()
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
                if not named and match[0].lower().startswith("bearer") and value[0].lower() == "token":
                    if re.compile(r"[ \t]+(?:if|and|or)\b").match(text, value.end()):
                        parts.extend((text[cursor:start], MASK))
                        cursor = value.end()
                        continue
                if not command and not trace and CONTINUATION.match(text, value.end()):
                    return "".join(parts) + text[cursor:start] + MASK
                # Do not interpret arbitrary expression syntax after a first operand.
                if named and "=" in match[0] and not command:
                    if value.end() > line_end:
                        line_end = LINE.match(text, value.end()).end()
                        last_special = max(text.rfind(c, value.end(), line_end) for c in "'\"(\x60")
                    more_words = plain and not ASSIGNMENT_AFTER_SPACE.match(text, value.end())
                    if (re.compile(r"[ \t]+[^ \t\r\n]").match(text, value.end())
                            and (not assignment or last_special >= value.end() or more_words)):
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


SHELL_HEADER = re.compile(
    r"""((?:-H[ \t]*|--header(?:=|[ \t]+))(["']))(?:Authorization|(?:Set-)?Cookie):"""
    r"""[^"'\\\r\n]*\2(?=[\s;]|$)""", re.I)
# Recognize only complete, flat words. Do not evaluate shell syntax. A quoted
# argument is one unit, so an assignment embedded in code never starts a word.
WORD = re.compile(r"""(?:[^ \t\r\n;'"\\$()]|'[^'\r\n]*'|"[^"\\\r\n]*"|\$\([^()'"\r\n\\]*\)|\$[\w{}]+)+""")
SPACE = re.compile(r"[ \t;]+")
ASSIGN = re.compile(r"(?:--[\w-]+|[A-Za-z_]\w*)=")


def _shell_assignments(text):
    if any(mark in text for mark in ("<<", "\n", "\r", "\\", "\x60", "$" + "{")):
        return {}
    if "$(" in text and ('"' in text or "'" in text):
        return {}
    ends = {}
    pos = 0
    while pos < len(text):
        space = SPACE.match(text, pos)
        if space:
            pos = space.end()
            continue
        word = WORD.match(text, pos)
        if not word or (word.end() < len(text) and text[word.end()] not in " \t;"):
            return {}
        end = word.end()
        quoted = text[pos] in "\"'" and text[end - 1] == text[pos]
        field = ASSIGN.match(text, pos + int(quoted))
        if field and field.end() < end - int(quoted):
            ends[field.end()] = end - int(quoted)
        pos = end
    return ends


def redact(text, *, shell=False):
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
    if shell and re.search(r"\bprintf\b", text) and "%" in text and (
            SPECIAL.search(text) or HEADER.search(text)
            or any(CREDENTIAL.search(field[1]) for field in FIELD.finditer(text))):
        return MASK
    if shell:
        # Hide the delimited header before interpreting folded HTTP fields.
        text = SHELL_HEADER.sub(lambda m: m[1] + MASK + m[2], text)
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
    text = _signed(text)
    text = URI.sub(_userinfo, text)
    text = _values(text, SPECIAL, shell=shell)
    text = _values(text, FIELD, named=True, shell=shell)
    return SHAPE.sub(MASK, text)
