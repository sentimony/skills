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
# Anchor identifiers and URI schemes so long words are scanned once.
FIELD = re.compile(r"""(?<![\w-])([\w-]+)(?:\\?["'])?\s*[:=]\s*""")
CREDENTIAL = re.compile(
    r"(?:token|secret|password|passwd|passphrase|pass|pwd|credentials?|key|cookie)(?:$|[_-])", re.I)
SPECIAL = re.compile(
    r"""\bAuthorization(?:\\?["'])?\s*:\s*(?:(?:Bearer|Basic)\s+)?|\bBearer\s+"""
    r"""|--(?:token|password|passwd|secret|api-key|access-token)\s+"""
    r"""|(?<!\S)(?:-u\s+|--user[= ]+)(?P<quote>["']?)[^\s:'"]*:""", re.I)
SIGNED = re.compile(r"([?&](?:amp;)?(?:t|code|sig|signature|X-Amz-Signature|X-Amz-Credential)=)"
                    r"""([^\s&#'"]+)""", re.I)
URI = re.compile(r"""(?<![\w+.-])([a-z][\w+.-]*://[^\s:/@'"]*:)([^\s'"]+)""", re.I)
COOKIE = re.compile(r"""(\b(?:Set-)?Cookie[ \t]*:[ \t]*)([^\r\n]+)""", re.I)
TOKEN = re.compile(r"""[^\s'"]+""")


def _cookie(match):
    items = match[2].split(";")
    # Preserve only known harmless attributes. A quoted semicolon makes
    # splitting ambiguous, so omit the entire header instead.
    if '"' in match[2] or "'" in match[2]:
        return match[1] + MASK
    for i, item in enumerate(items):
        if i and item.strip().lower() in {"secure", "httponly", "path=/"}:
            continue
        name, sep, _ = item.partition("=")
        items[i] = name + "=" + MASK if sep else MASK
    return match[1] + ";".join(items)


def _userinfo(match):
    password, at, rest = match[2].partition("@")
    if not at or (re.match(r"^\d+/", password) and not match[1].endswith("://:")):
        return match[0]
    return match[1] + MASK + at + rest


def _values(text, pattern, named=False):
    parts, cursor = [], 0
    for match in pattern.finditer(text):
        if match.start() < cursor:
            continue
        if named and (not CREDENTIAL.search(match[1]) or match[1].lower() == "hotkey"):
            continue
        if named and match[1].lower() in {"cookie", "set-cookie"} and COOKIE.match(text, match.start()):
            continue
        start = match.end()
        outer = None if named else match["quote"]
        quote = outer or next((q for q in ('\\"', "\\'", '"', "'") if text.startswith(q, start)), "")
        if quote:
            if not outer:
                start += len(quote)
            end = text.find(quote, start)
            while end > start and text[end - 1] == "\\":
                end = text.find(quote, end + len(quote))
            if end < 0:
                end = len(text)
        else:
            token = TOKEN.match(text, start)
            if not token or token[0] == "null":
                continue
            if named and match[1] == 'PWD' and token[0].startswith('/'):
                continue
            if not named and re.fullmatch(r"-u\s+\d+:", match[0]) and token[0].isdigit():
                continue
            if named and (text[start] in "{[" or "\n" in match[0] or "\r" in match[0]):
                # Unknown container or a subsequent assignment. Do not consume
                # just its name and expose its value.
                return "".join(parts) + text[cursor:start] + MASK
            end = token.end()
        parts.extend((text[cursor:start], MASK))
        cursor = end
    return "".join(parts) + text[cursor:]


def redact(text):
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
    text = COOKIE.sub(_cookie, text)
    text = SIGNED.sub(lambda m: m[0] if m[2].isdigit() and len(m[2]) <= 3 else m[1] + MASK, text)
    text = URI.sub(_userinfo, text)
    text = _values(text, SPECIAL)
    text = _values(text, FIELD, named=True)
    return SHAPE.sub(MASK, text)
