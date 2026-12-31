"""Synthetic secret contract for offline tests, version 1.

Every value is derived in memory from SEED. Never write generated values to files or logs:
report case ids only. Stdlib only, no network.
"""
import base64
import hashlib
import json
import re
import string
import urllib.parse

VERSION = 1
SEED = "offline-excerpt-contract-v1"
MASK = "<redacted>"
ALNUM = string.ascii_letters + string.digits
WINDOW = 8  # a leftover of this many characters counts as a leak


def gen(case, alphabet, length):
    """Deterministic value: SHA-256 stream with rejection sampling, so it has no modulo bias."""
    out, block, limit = [], 0, 256 - 256 % len(alphabet)
    while len(out) < length:
        for byte in hashlib.sha256(f"{SEED}:{case}:{block}".encode()).digest():
            if byte < limit and len(out) < length:
                out.append(alphabet[byte % len(alphabet)])
        block += 1
    return "".join(out)


def b64url(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def fmt(kind):
    """Full-length value of a known token format."""
    if kind == "glpat":
        return "glpat-" + gen(kind, ALNUM + "_-", 20)
    if kind == "ghp":
        return "ghp_" + gen(kind, ALNUM, 36)
    if kind == "akia":
        return "AKIA" + gen(kind, string.ascii_uppercase + "234567", 16)
    if kind == "xoxb":
        return "-".join(["xoxb", gen("xoxb1", string.digits, 12), gen("xoxb2", string.digits, 12),
                         gen("xoxb3", ALNUM, 24)])
    if kind == "aiza":
        return "AIza" + gen(kind, ALNUM + "_-", 35)
    if kind == "npm":
        return "npm_" + gen(kind, ALNUM, 36)
    if kind == "jwt":
        head = b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
        body = b64url(json.dumps({"sub": gen("jwt-sub", ALNUM, 24)}).encode())
        return ".".join([head, body, gen("jwt-sig", ALNUM + "_-", 43)])
    if kind == "pem":
        return "\n".join(gen(f"pem{n}", ALNUM + "+/", 64) for n in range(5))
    if kind == "opaque":  # changes under URL encoding, has no known prefix
        return gen("opaque-a", ALNUM, 14) + "+/" + gen("opaque-b", ALNUM, 14) + "=="
    raise ValueError(kind)


# id, input, expected output (None: the input with the value masked). {V} is the value.
NAMED = [
    ("C01", "API_TOKEN={V}", None),
    ("C02", "PRIVATE-TOKEN: {V}", None),
    ("C03", "Authorization: Bearer {V}", None),
    ("C04", '{"password": "{V}"}', None),
    ("C05", "accessToken: {V}", None),
    ("C06", "clientSecret={V}", None),
    ("C07", "AWS_SECRET_ACCESS_KEY={V}", None),
    ("C08", "--password={V}", None),
    ("C10", "Authorization: Basic {V}", None),
    ("C11", "https://user:{V}@host.example/x", None),
    ("C12", "curl -u me:{V} https://h", None),
    ("C13", r'{\"api_key\": \"{V}\"}', None),
    ("C14", 'PASSWORD="aa {V} bb"', 'PASSWORD="' + MASK + '"'),
    ("C15", "PASSPHRASE={V}", None),
    ("C16", "DB_CREDENTIALS={V}", None),
    ("C17", "Cookie: session={V}", None),
    ("C24", "DB_PWD={V}", None),
    ("C25", "DATABASE_URL=postgres://u:{V}@h/db", None),
    ("C26", "Set-Cookie: session={V}; Path=/; HttpOnly", None),
    ("C27", '{\n  "client_secret":\n    "{V}"\n}', None),
    ("C28", 'PASSWORD="aa {V}', 'PASSWORD="' + MASK),  # the closing quote is cut off
    ("C29", "https://example.test/embed/x?t={V}&lang=uk", None),
    ("C30", "https://example.test/cb?code={V}", None),
    ("C31", "https://example.test/o?X-Amz-Signature={V}&x=1", None),
]
# Values recognized by their own shape, in neutral text.
SHAPED = [("C09", "glpat"), ("C18", "akia"), ("C19", "xoxb"), ("C20", "aiza"),
          ("C21", "npm"), ("C22", "jwt"), ("C32", "ghp")]
# Harmless look-alikes: the output equals the input.
CONTROLS = [
    ("K01", "tap=true hotkey=true app=false"), ("K02", "https://example.test/?t=90"),
    ("K03", "API_KEY="), ("K04", "API_TOKEN=null"), ("K05", "https://example.test/embed/x"),
    ("K06", "https://example.test/?code=200"), ("K07", "AKIA is a key id prefix"),
    ("K08", "npm_config_cache=/tmp/cache"), ("K09", "xoxb-1 is too short"),
    ("K10", "AIzaShort"), ("K11", "eyJhbGciOi is a header start"),
    ("K12", "commit " + "0123456789abcdef" * 2 + "01234567"),
]


def cases():
    """Yield (id, input, expected, value)."""
    for case, template, expected in NAMED:
        value = gen(case, "0123456789abcdef", 64) if case == "C31" else gen(case, ALNUM, 43)
        yield (case, template.replace("{V}", value),
               template.replace("{V}", MASK) if expected is None else expected, value)
    for case, kind in SHAPED:
        value = fmt(kind)
        yield case, f"see {value} end", f"see {MASK} end", value
    begin, end = "-----BEGIN PRIVATE KEY-----", "-----END PRIVATE KEY-----"
    value = fmt("pem")
    yield "C23", f"{begin}\n{value}\n{end}", f"{begin} {MASK} {end}", value
    yield "C33", f"{begin}\n{value}", f"{begin} {MASK}", value  # END is cut off


def cut_case(width):
    """A named secret that straddles an output limit of width characters."""
    value = gen("C34", ALNUM, 43)
    return "C34", "x" * (width - 20) + " API_TOKEN=" + value, value


def forms(value):
    """The value as it travels: raw, URL-encoded, Base64 alone or inside a longer string."""
    raw = value.encode()
    found = {value, urllib.parse.quote(value, safe=""), urllib.parse.quote_plus(value)}
    for shift in range(3):
        # Drop the characters that mix the value with its unknown neighbours.
        core = base64.b64encode(b"\0" * shift + raw).decode().rstrip("=")
        core = core[(0, 2, 3)[shift]:]
        if (shift + len(raw)) % 3:
            core = core[:-1]
        found |= {core, core.translate(str.maketrans("+/", "-_"))}
    return found


def leaks(text, value):
    """True when any WINDOW characters of any form of the value survive in text."""
    text = "".join(text.split())
    for form in forms(value):
        form = "".join(form.split())
        if any(form[i:i + WINDOW] in text for i in range(len(form) - WINDOW + 1)):
            return True
    return False


def same(actual, expected):
    """Exact match after whitespace runs are collapsed."""
    return " ".join(actual.split()) == " ".join(expected.split())


def run(clean, width=None):
    """Check clean(text) -> text; return the ids of failed cases, never their values."""
    failed = []
    for case, text, expected, value in cases():
        out = clean(text)
        if leaks(out, value):
            failed.append(case + ":leak")
        elif not same(out, expected):
            failed.append(case + ":text")
    for case, text in CONTROLS:
        if not same(clean(text), text):
            failed.append(case + ":changed")
    if width:
        case, text, value = cut_case(width)
        if leaks(clean(text)[:width], value):
            failed.append(case + ":leak")
    return failed


def self_test():
    """The checker must see a prefix, a middle and a suffix left behind, in every form."""
    for case, _, _, value in list(cases()) + [("opaque", "", "", fmt("opaque"))]:
        assert not leaks(MASK, value), case
        for form in forms(value):
            form, mid = "".join(form.split()), len("".join(form.split())) // 2
            for part in (form[:WINDOW], form[mid:mid + WINDOW], form[-WINDOW:]):
                assert leaks(f"a {part} b", value), case
        for pair in ("me:", "user:", "oauth2:"):
            assert leaks(base64.b64encode((pair + value).encode()).decode(), value), case
    assert re.fullmatch(r"AKIA[A-Z2-7]{16}", fmt("akia"))
    assert [c[1] for c in cases()] == [c[1] for c in cases()]


if __name__ == "__main__":
    self_test()
    print("contract", VERSION, "cases", len(list(cases())) + 1, "controls", len(CONTROLS), "self-test ok")
