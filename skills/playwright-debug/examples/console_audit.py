import json
import hashlib
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

# Browser exceptions can include page URLs, response text, or other untrusted data.
sys.excepthook = lambda *_: print('Audit failed; details omitted.', file=sys.stderr)

# Example: checkpointed multi-page console audit. Each route keeps its result if
# another route fails, so a long crawl does not discard prior observations.

BASE = 'http://127.0.0.1:5173'  # Confirm host and extract only the port locally
ROUTES = ['/', '/about', '/settings']  # Replace with your routes
LOGIN = None  # Or {'path': '/login'} for the owner to sign in manually in a fresh browser
# Observation profile: what the pages are crawled as. It is stored in the checkpoint, and a
# different profile starts a fresh crawl. 'auth_role' is a label only (never credentials);
# keep it in step with LOGIN.
PROFILE = {'locale': 'en-US', 'viewport': {'width': 1280, 'height': 720}, 'auth_role': None}
# Set this to an element that exists only after hydration; never an SSR-present one.
# While it is None, wait_until_hydrated() does nothing: no hydration is verified anywhere
# in this run, and the 'hydration-error' status below can never be reported.
CLIENT_ONLY_SELECTOR = None
OUTPUT = Path('/tmp/console-audit.json')  # Delete this file to force a fresh crawl
# Keep OUTPUT outside the checkout or gitignored: an untracked file there changes the
# tree_identity() status hash, so the checkpoint would never resume.

NOISE_TYPES = ('log', 'debug', 'info')  # Dev-server noise; signal is warning/error/pageerror
MAX_LEN = 500  # Reject malformed checkpoint labels beyond this bound
MAX_MESSAGES = 200  # Bound each route's checkpoint even when a page emits repeated noise

# Only fixed observation labels can leave the process or be accepted from a checkpoint.
# Labels deduplicate only within one process. After resume the same message gets a new
# label; saved numbers must not be treated as cross-run message identities.
OBSERVATION = re.compile(r'\[(?:console\.(?:warning|error|other)|pageerror|requestfailed|http [45][0-9][0-9]|navigation-error)\] observation [1-9][0-9]{0,6}')
OBSERVATIONS = {}
NEXT_OBSERVATION = 1


def origin(url):
    """Return a normalized origin, rejecting credentials and non-HTTP URLs."""
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None:
            raise ValueError
        port = parsed.port if parsed.port is not None else (443 if parsed.scheme == 'https' else 80)
        return (parsed.scheme, parsed.hostname.lower(), port)
    except ValueError:
        raise ValueError('Invalid approved origin') from None


def check_origin(url):
    if origin(url) != origin(BASE):
        raise ValueError('Navigation left the approved origin')


def require_interactive():
    if LOGIN and not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise SystemExit('Manual sign-in requires an interactive terminal; run the audit directly.')


def goto_approved(page, url):
    page.goto(url, wait_until='domcontentloaded')
    check_origin(page.url)


def track_main_frame(page, frame, violation):
    """Remember an off-origin main-frame navigation even if it later returns."""
    if frame != page.main_frame:
        return
    try:
        check_origin(frame.url)
    except ValueError:
        violation[0] = True


def track_navigation_request(page, request, violation):
    """Observe each navigation request, including intermediate HTTP redirects."""
    try:
        if not request.is_navigation_request():
            return
        if request.frame != page.main_frame:
            return
        check_origin(request.url)
    except (PlaywrightError, ValueError):
        # A navigation without a readable frame cannot be verified as in scope.
        violation[0] = True


def failed_request(messages, request):
    add_message(messages, '[requestfailed] ' + request.url + ' ' + (request.failure or 'unknown'))


def wait_until_hydrated(page):
    """App-specific hydration gate. SSR markup exists before handlers are attached.

    Replace with either a client-only selector, or a harmless probe: act on a concrete
    control, assert the observable change, then restore it.
    """
    if CLIENT_ONLY_SELECTOR:
        page.wait_for_selector(CLIENT_ONLY_SELECTOR, timeout=5000)


def login(page):
    """Let the owner sign in manually without collecting the login page or credentials."""
    violation = [False]
    page.on('framenavigated', lambda frame: track_main_frame(page, frame, violation))
    page.on('request', lambda request: track_navigation_request(page, request, violation))
    goto_approved(page, BASE + LOGIN['path'])
    if violation[0]:
        raise ValueError('Navigation left the approved origin')
    scheme, host, port = origin(BASE)
    answer = input(f'Sign in manually in the separate browser only at {scheme}://{host}:{port}, '
                   'only if login redirects are trusted and no popup or new tab is required. '
                   'Type done after sign-in; otherwise '
                   'press Enter to stop. Never type credentials here. ')
    if answer.strip().lower() != 'done':
        raise SystemExit('Manual sign-in was not confirmed; audit stopped.')
    # Let the synchronous driver deliver events queued while the user signed in.
    page.wait_for_timeout(1)
    check_origin(page.url)
    if violation[0]:
        raise ValueError('Navigation left the approved origin')


def usable_result(value):
    """A resumed route entry is only usable if it has the shape this script itself writes.

    The error_code key must be present whatever the status says: the report below reads
    result['error_code'] directly, and an entry that merely omits the key would be skipped
    by the crawl loop (its status already says 'ok') and only raise KeyError at report time.
    'ok' and 'incomplete' carry it as None: the script leaves it None until an error branch
    overwrites the status away from 'incomplete'. 'hydration-error' and
    'navigation-error' carry fixed error codes. The report prints them directly, so
    accepting arbitrary strings would expose planted checkpoint content.

    Messages and counts are checked against the bounds the writer below actually
    enforces, not merely for being a dict of numbers. add_message() records fixed labels
    instead of raw text and stops appending at MAX_MESSAGES, and
    counted() only ever emits counts of one or more - so a count of zero, a total past
    MAX_MESSAGES, an over-long key, or a key outside the fixed label format
    describes a file this script could not have written. Accepting those would let a
    hand-edited or planted checkpoint mark routes 'ok' - skipping them entirely - while
    the report prints attacker-chosen text as if the crawl had observed it.
    """
    if not isinstance(value, dict):
        return False
    status = value.get('status')
    if status not in ('ok', 'incomplete', 'hydration-error', 'navigation-error'):
        return False
    if 'error_code' not in value:
        return False
    error_code = value['error_code']
    if status in ('ok', 'incomplete'):
        if error_code is not None:
            return False
    elif error_code not in ('Error', 'TimeoutError'):
        return False
    counts = value.get('messages')
    if not isinstance(counts, dict):
        return False
    total = 0
    for message, count in counts.items():
        if not isinstance(message, str) or len(message) > MAX_LEN:
            return False
        if not OBSERVATION.fullmatch(message):
            return False
        # isinstance(True, int) is True, and the report sums these.
        if not isinstance(count, int) or isinstance(count, bool) or count < 1:
            return False
        total += count
    return total <= MAX_MESSAGES


def tree_identity():
    """Identify the checkout the crawl runs against: HEAD plus a hash of the dirty state.

    A checkpoint written under another HEAD or another set of uncommitted changes
    describes a different build, so its finished routes must be crawled again. Outside
    a git checkout both fields are None. The status hash covers which files are
    changed, not their content: a further edit to an already modified file keeps it.
    """
    def git(*args):
        try:
            done = subprocess.run(['git', *args], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout if done.returncode == 0 else None

    head = git('rev-parse', 'HEAD')
    status = git('status', '--porcelain')
    return {
        'head': head.strip() if head else None,
        'status': hashlib.sha256(status.encode()).hexdigest() if status is not None else None,
    }


# Taken once at the start, so a checkout that moves mid-crawl never relabels earlier results.
TREE = tree_identity()
STOPPED = False  # set once the checkout changed; no later write runs


def load_checkpoint():
    """Resume a previous crawl's results, but only when they describe this same crawl.

    A checkpoint from a different BASE, ROUTES list, PROFILE or tree_identity(), or one that
    fails to parse, is not a partial version of this run - loading it anyway could silently skip
    routes that were never actually crawled under this configuration. Any mismatch
    or read error starts clean instead, and individual route entries that don't have
    this script's shape are dropped rather than crashing the crawl or the report.

    Entries are also restricted to the routes this run crawls. The header check only
    proves the stored ROUTES list matches; a file can still carry result entries for
    routes outside it, and those would be printed in the report as observations this run
    never made.
    """
    if not OUTPUT.exists():
        return {}
    try:
        checkpoint = json.loads(OUTPUT.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(checkpoint, dict):
        return {}
    if checkpoint.get('base') != BASE or checkpoint.get('routes') != ROUTES:
        return {}
    if checkpoint.get('tree') != TREE:
        return {}  # Another checkout or tree state: the old observations may not hold
    if checkpoint.get('profile') != PROFILE:
        return {}  # Another locale, viewport or auth role: the old observations may not hold
    previous_results = checkpoint.get('results')
    if not isinstance(previous_results, dict):
        return {}
    return {route: value for route, value in previous_results.items()
            if route in ROUTES and usable_result(value)}


def next_observation(results):
    """Continue after the highest validated label in a resumed checkpoint."""
    return 1 + max(
        (int(message.rsplit(' ', 1)[1]) for result in results.values()
         for message in result['messages']), default=0)


def restore_observation_counter(results):
    global NEXT_OBSERVATION
    NEXT_OBSERVATION = next_observation(results)


results = load_checkpoint()
restore_observation_counter(results)
if results:
    # Resume is silent otherwise: re-running after a fix would reprint the old results
    # verbatim and look like the fix changed nothing.
    finished = sum(1 for route in ROUTES if results.get(route, {}).get('status') == 'ok')
    print(f'Resumed {OUTPUT}: {finished} of {len(ROUTES)} route(s) already finished and '
          f'will be skipped; delete that file to force a fresh crawl.')


def write_checkpoint():
    """Persist bounded route observations before any browser cleanup."""
    global STOPPED
    if STOPPED:
        # The cleanup write after a stop: the tree may look restored, but the routes
        # in between ran on another checkout.
        return
    if tree_identity() != TREE:
        # A route may have run on the new tree: saving it under TREE would mix the two.
        STOPPED = True
        raise SystemExit('The checkout changed during the crawl; nothing more is saved. '
                         'Rerun on a stable checkout.')
    checkpoint = {'base': BASE, 'routes': ROUTES, 'tree': TREE, 'profile': PROFILE,
                  'results': results}
    temporary = OUTPUT.with_suffix(OUTPUT.suffix + '.tmp')
    temporary.write_text(json.dumps(checkpoint, indent=2, sort_keys=True), encoding='utf-8')
    temporary.replace(OUTPUT)  # Atomic: a kill mid-write cannot truncate OUTPUT


def add_message(messages, message):
    """Record one observation from the page under audit, without its raw content.

    This is where untrusted text enters the run. Only fixed labels leave for the
    terminal and checkpoint; raw text is used in memory to distinguish observations.
    """
    global NEXT_OBSERVATION
    if len(messages) < MAX_MESSAGES:
        # Raw page data stays in memory only. A label preserves distinct observations
        # without guessing which arbitrary fragments may be credentials.
        kind = message.split(']', 1)[0] + ']'
        if kind.startswith('[console.') and kind not in ('[console.warning]', '[console.error]'):
            kind = '[console.other]'
        if not re.fullmatch(r'\[(?:console\.(?:warning|error|other)|pageerror|requestfailed|http [45][0-9][0-9]|navigation-error)\]', kind):
            kind = '[navigation-error]'
        if message not in OBSERVATIONS:
            if NEXT_OBSERVATION > 9999999:
                return
            OBSERVATIONS[message] = NEXT_OBSERVATION
            NEXT_OBSERVATION += 1
        messages.append(f'{kind} observation {OBSERVATIONS[message]}')


def counted(messages):
    """Deduplicate a route's bounded message list."""
    counts = {}
    for message in messages:
        counts[message] = counts.get(message, 0) + 1
    return counts


def finalize_result(result, messages, route_finished, origin_violation):
    if origin_violation:
        result['status'] = 'navigation-error'
        result['error_code'] = 'Error'
    result['messages'] = counted(messages)
    if route_finished and result['status'] == 'incomplete':
        result['status'] = 'ok'


require_interactive()
check_origin(BASE)
with sync_playwright() as p:
    browser = None
    context = None
    try:
        browser = p.chromium.launch(headless=not bool(LOGIN))
        # One context for the whole audit so a login session carries across routes.
        context = browser.new_context(locale=PROFILE['locale'], viewport=PROFILE['viewport'])

        if LOGIN:
            page = context.new_page()
            try:
                login(page)
            finally:
                page.close()

        for route in ROUTES:
            if results.get(route, {}).get('status') == 'ok':
                continue  # Already recorded a clean run for this route in a resumed checkpoint

            messages = []
            # 'ok' has to mean "finished", not "started": the finally below persists this
            # entry unconditionally, and a resumed crawl skips whatever says 'ok'.
            result = {'status': 'incomplete', 'messages': {}, 'error_code': None}
            results[route] = result
            page = None
            route_finished = False  # Reset per route: a prior route's success must not leak in
            origin_violation = [False]

            try:
                # A fresh page per route prevents logs from mixing between pages.
                # Each handler binds this route's list as a default argument (m=messages):
                # a bare closure would read whatever `messages` names at call time, and a
                # handler still firing during the next route's teardown would file its
                # observation under that route instead.
                page = context.new_page()
                page.on('framenavigated', lambda frame, p=page, v=origin_violation:
                        track_main_frame(p, frame, v))
                page.on('request', lambda request, p=page, v=origin_violation:
                        track_navigation_request(p, request, v))
                page.on('console', lambda msg, m=messages: msg.type not in NOISE_TYPES
                        and add_message(m, f'[console.{msg.type}] {msg.text}'))
                page.on('pageerror', lambda err, m=messages: add_message(m, f'[pageerror] {err}'))
                # requestfailed is a hint, not proof - see "Interpreting Failures" in SKILL.md.
                page.on('requestfailed', lambda req, m=messages: failed_request(m, req))
                page.on('response', lambda res, m=messages: res.status >= 400
                        and add_message(m, f'[http {res.status}] {res.url}'))

                goto_approved(page, BASE + route)
                try:
                    # This proves only that SSR or initial client rendering produced text.
                    page.wait_for_function(
                        '() => document.body.innerText.trim().length > 0', timeout=5000)
                except PlaywrightTimeoutError:
                    pass  # Text-free canvas/WebGL pages can still produce useful audit evidence.

                try:
                    # Gate: block until the app is interactive. Choose CLIENT_ONLY_SELECTOR
                    # during recon; there is no generic hydration marker.
                    wait_until_hydrated(page)
                except PlaywrightTimeoutError as error:
                    result['status'] = 'hydration-error'
                    result['error_code'] = 'TimeoutError'
                # Collection window, not a gate: even once hydration is confirmed above,
                # hydration warnings and async errors still arrive after domcontentloaded,
                # so keep this fixed pause purely to collect late console output.
                page.wait_for_timeout(2500)
                # Only a flag here, not the status: teardown below still produces messages
                # for this route, so 'ok' cannot be decided before they are counted.
                page.wait_for_timeout(1)  # Deliver events queued at the collection boundary.
                check_origin(page.url)
                route_finished = True
            except Exception as error:
                result['status'] = 'navigation-error'
                result['error_code'] = 'Error'
                add_message(messages, f'[navigation-error] {error}')
            finally:
                # Close first: handlers can still fire during teardown, and those
                # events belong to this route's list.
                if page is not None:
                    try:
                        page.close()
                    except PlaywrightError:
                        pass
                # Count first, promote last: Ctrl-C is not an Exception, so an interrupt
                # anywhere above - page.close() is a real IPC round-trip - arrives here
                # with 'incomplete' still set. Ordering matters: the status can never say
                # 'ok' without the messages that back it. 'hydration-error' and
                # 'navigation-error' are not 'incomplete', so they are never promoted.
                finalize_result(result, messages, route_finished, origin_violation[0])
                write_checkpoint()
    finally:
        # A final write preserves the last completed route even if context cleanup fails.
        write_checkpoint()
        if context is not None:
            try:
                context.close()
            finally:
                if browser is not None:
                    browser.close()
        elif browser is not None:
            browser.close()

def print_report():
    print('Content omitted: console text, page errors, URLs, response bodies, and exception text.')
    for route, result in results.items():
        counts = result['messages']
        total = sum(counts.values())
        print(f"\n=== {route}: {result['status']}, {total} messages, {len(counts)} unique ===")
        if result['error_code']:
            print(f"  error: {result['error_code']}")
        for message, count in sorted(counts.items(), key=lambda item: -item[1]):
            prefix = f'{count}x ' if count > 1 else ''
            print(f'  {prefix}{message}')


print_report()
