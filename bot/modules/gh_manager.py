from asyncio import to_thread
from html import escape
from io import BytesIO
from os import makedirs, path as ospath
from re import fullmatch
from re import split as re_split
from re import sub as re_sub
from shutil import rmtree
from secrets import token_hex

from github import GithubException
from pyrogram import filters
from pyrogram.enums import ButtonStyle
from pyrogram.types import ReplyParameters

try:
    from pyrogram.errors import ListenerTimeout
except ImportError:
    from wzgram.errors import ListenerTimeout

from .. import DOWNLOAD_DIR, LOGGER, user_data
from ..core.config_manager import Config
from ..helpers import gh_client as gh
from ..helpers.bot_utils import new_task, update_user_ldata
from ..helpers.db_handler import database
from ..helpers.message_utils import (
    ButtonMaker,
    delete_message,
    edit_message,
    send_file,
    send_message,
)

SESS = {}
ACTIVE = {}
PENDING = {}
PER_REPOS = 8
PER_ITEMS = 10
MAX_FILE = 50 * 1024 * 1024
MAX_ZIP = 100 * 1024 * 1024
MAX_DL = 200 * 1024 * 1024
DANGER = ButtonStyle.DANGER
PRIMARY = ButtonStyle.PRIMARY


def _s(uid):
    if uid not in SESS:
        SESS[uid] = {}
        saved = user_data.get(uid, {}).get("GH_COMMIT_MSG")
        if saved:
            SESS[uid]["commit_msg"] = saved
    return SESS[uid]


def _busy(uid, delta):
    n = ACTIVE.get(uid, 0) + delta
    if n > 0:
        ACTIVE[uid] = n
    else:
        ACTIVE.pop(uid, None)


def _ready():
    return bool(str(Config.GITHUB_PAT or "").strip())


def _msg(s, default):
    return s.get("commit_msg") or default


def _valid_name(name):
    return bool(fullmatch(r"[A-Za-z0-9._\-]{1,100}", name or ""))


def _err(e):
    if isinstance(e, GithubException):
        msg = e.data.get("message", str(e)) if isinstance(e.data, dict) else str(e)
        return f"GitHub {e.status}: {msg}"
    return f"{type(e).__name__}: {e}"


def _size(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"


def _workdir():
    path = ospath.join(DOWNLOAD_DIR, "github", token_hex(6))
    makedirs(path, exist_ok=True)
    return path


def _vis(private):
    return "◉ Private" if private else "○ Public"


def _named(raw, name):
    bio = BytesIO(raw)
    bio.name = name
    return bio


def _back_btn(uid, label="↩ Back to files"):
    b = ButtonMaker()
    b.data_button(label, f"gh {uid} ls c")
    return b.build_menu(1)


async def _ask_in(chat, uid, notify, prompt, flt=filters.text, timeout=120, **kwargs):
    try:
        ans = await chat.ask(
            f"{prompt}\n\n<i>/cancel to abort · {timeout}s</i>",
            filters=flt & filters.user(uid),
            timeout=timeout,
            **kwargs,
        )
    except ListenerTimeout:
        await send_message(notify, "<i>Timed out.</i>")
        return None
    if ans.text and ans.text.strip().lower().startswith("/cancel"):
        await send_message(ans, "<i>Cancelled.</i>")
        return None
    return ans


async def _ask(query, prompt, flt=filters.text, timeout=120):
    return await _ask_in(query.message.chat, query.from_user.id, query.message, prompt, flt, timeout)


async def _content(client, ans):
    if ans.document:
        if (ans.document.file_size or 0) > MAX_FILE:
            raise ValueError(f"File too large (max {_size(MAX_FILE)}).")
        f = await client.download_media(ans, in_memory=True)
        return bytes(f.getbuffer())
    return (ans.text or "").encode("utf-8")


async def show_home(uid, msg, edit=True):
    b = ButtonMaker()
    if _ready():
        b.data_button("▸ My Repos", f"gh {uid} repos 0")
        b.data_button("⊕ New Repo", f"gh {uid} newrepo")
        b.data_button("⇩ Get Repo / ZIP", f"gh {uid} getzip")
        b.data_button("★ Fork / Star by URL", f"gh {uid} xrepo")
        b.data_button("◈ Account", f"gh {uid} acc")
        text = "⌬ <b><u>GitHub Manager</u></b>\n┖ <i>Manage repos and files from Telegram.</i>"
    else:
        text = (
            "⌬ <b><u>GitHub Manager</u></b>\n"
            "┖ <i>GITHUB_PAT is not set. Add it from /bsetting.</i>"
        )
    b.data_button("Close", f"gh {uid} close", position="footer", style=DANGER)
    fn = edit_message if edit else send_message
    await fn(msg, text, b.build_menu(2))


async def show_repos(uid, msg, page):
    s = _s(uid)
    items, total = await to_thread(gh.list_repos, page, PER_REPOS)
    s["repos"], s["rpage"] = items, page
    b = ButtonMaker()
    for i, r in enumerate(items):
        b.data_button(f"{'◉' if r['private'] else '○'} {r['name']}", f"gh {uid} repo {i}")
    if page > 0:
        b.data_button("← Prev", f"gh {uid} repos {page - 1}", position="f_body")
    if (page + 1) * PER_REPOS < total:
        b.data_button("Next →", f"gh {uid} repos {page + 1}", position="f_body")
    b.data_button("Home", f"gh {uid} home", position="footer")
    b.data_button("Close", f"gh {uid} close", position="footer", style=DANGER)
    text = f"⌬ <b><u>Your Repositories</u></b> <i>({total})</i>"
    if not items:
        text += "\n┖ <i>No repositories yet.</i>"
    await edit_message(msg, text, b.build_menu(1))


async def show_repo(uid, msg):
    s = _s(uid)
    r = s["info"]
    b = ButtonMaker()
    b.data_button("▸ Browse Files", f"gh {uid} ls r")
    b.data_button(f"⎇ Branch: {s['branch']}", f"gh {uid} br")
    b.data_button("⇧ Push ZIP", f"gh {uid} zip")
    b.data_button("⇧ Upload Files", f"gh {uid} up")
    b.data_button("✎ New File", f"gh {uid} nf")
    b.data_button("⎘ Import URL", f"gh {uid} imp")
    b.data_button("⇩ Download ZIP", f"gh {uid} dlz")
    b.data_button("✎ Commit Msg", f"gh {uid} cm")
    b.data_button("⇄ Pull Requests", f"gh {uid} pr")
    b.data_button("◷ Releases", f"gh {uid} rel")
    b.data_button("⟳ Actions", f"gh {uid} act")
    b.data_button("≡ Settings", f"gh {uid} set")
    b.data_button("Back", f"gh {uid} repos {s.get('rpage', 0)}", position="footer")
    b.data_button("Close", f"gh {uid} close", position="footer", style=DANGER)
    cm = s.get("commit_msg")
    text = (
        f"⌬ <b><u>{escape(r['full_name'])}</u></b>\n"
        f"┠ <b>Visibility:</b> {_vis(r['private'])}\n"
        f"┠ <b>Default Branch:</b> <code>{escape(r['branch'])}</code>\n"
        f"┠ <b>Active Branch:</b> <code>{escape(s['branch'])}</code>\n"
        f"┠ <b>Commit Msg:</b> <code>{escape(cm) if cm else 'auto'}</code>\n"
        f"┠ <b>About:</b> {escape(r['desc']) or '—'}\n"
        f"┖ <a href='{r['url']}'>Open on GitHub</a>"
    )
    await edit_message(msg, text, b.build_menu(2))


async def show_branches(uid, msg):
    s = _s(uid)
    names = await to_thread(gh.list_branches, s["repo"])
    s["branches"] = names
    b = ButtonMaker()
    for i, n in enumerate(names):
        mark = "✓ " if n == s["branch"] else ""
        b.data_button(f"{mark}⎇ {n}", f"gh {uid} brs {i}")
    b.data_button("⊕ New Branch", f"gh {uid} brnew", position="f_body")
    b.data_button("⇄ Merge to Default", f"gh {uid} bmerge", position="f_body")
    b.data_button("⌫ Delete Active", f"gh {uid} bdel", position="f_body", style=DANGER)
    b.data_button("Back", f"gh {uid} repomenu", position="footer")
    b.data_button("Close", f"gh {uid} close", position="footer", style=DANGER)
    await edit_message(
        msg,
        f"⌬ <b><u>Branches</u></b>\n┖ <b>Active:</b> <code>{escape(s['branch'])}</code>",
        b.build_menu(1),
    )


async def show_dir(uid, msg):
    s = _s(uid)
    path, page = s.get("path", ""), s.get("page", 0)
    items = await to_thread(gh.list_dir, s["repo"], path, s["branch"])
    s["items"] = items
    b = ButtonMaker()
    start = page * PER_ITEMS
    for i, it in enumerate(items[start : start + PER_ITEMS], start):
        if it["type"] == "dir":
            b.data_button(f"▸ {it['name']}/", f"gh {uid} ls i{i}")
        else:
            b.data_button(f"· {it['name']}", f"gh {uid} file {i}")
    if page > 0:
        b.data_button("←", f"gh {uid} ls p{page - 1}", position="f_body")
    if start + PER_ITEMS < len(items):
        b.data_button("→", f"gh {uid} ls p{page + 1}", position="f_body")
    if path:
        b.data_button("↑ Up", f"gh {uid} ls u", position="l_body")
    b.data_button("⇧ Upload", f"gh {uid} up", position="l_body")
    b.data_button("✎ New File", f"gh {uid} nf", position="l_body")
    b.data_button("Repo", f"gh {uid} repomenu", position="footer")
    b.data_button("Close", f"gh {uid} close", position="footer", style=DANGER)
    text = f"⌬ <code>{escape(s['repo'])}@{escape(s['branch'])}:/{escape(path)}</code>"
    if not items:
        text += "\n┖ <i>Empty folder.</i>"
    await edit_message(msg, text, b.build_menu(1))


async def show_file(uid, msg):
    s = _s(uid)
    f = s["file"]
    b = ButtonMaker()
    b.data_button("◉ View", f"gh {uid} view")
    b.data_button("⇩ Download", f"gh {uid} dl")
    b.data_button("✎ Replace Content", f"gh {uid} edit")
    b.data_button("⇄ Find & Replace", f"gh {uid} fr")
    b.data_button("⌫ Delete", f"gh {uid} del", style=DANGER)
    b.data_button("Back", f"gh {uid} ls c", position="footer")
    b.data_button("Close", f"gh {uid} close", position="footer", style=DANGER)
    text = (
        f"⌬ <b>{escape(f['name'])}</b>\n"
        f"┠ <b>Path:</b> <code>{escape(f['path'])}</code>\n"
        f"┖ <b>Size:</b> {_size(f['size'])}"
    )
    await edit_message(msg, text, b.build_menu(2))


async def do_new_repo(query):
    uid = query.from_user.id
    ans = await _ask(query, "⊕ Send the new <b>repo name</b> (letters, numbers, <code>-_.</code>):")
    if not ans:
        return
    name = (ans.text or "").strip().replace(" ", "-")
    if not _valid_name(name):
        return await send_message(ans, "✗ Invalid name.")
    _s(uid)["new_name"] = name
    b = ButtonMaker()
    b.data_button("◉ Private", f"gh {uid} mk 1")
    b.data_button("○ Public", f"gh {uid} mk 0")
    b.data_button("Cancel", f"gh {uid} home", style=DANGER)
    await send_message(ans, f"Create <code>{escape(name)}</code> as:", b.build_menu(2))


async def do_rename(query):
    uid = query.from_user.id
    s = _s(uid)
    ans = await _ask(query, f"↻ Send the new name for <code>{escape(s['info']['name'])}</code>:")
    if not ans:
        return
    name = (ans.text or "").strip().replace(" ", "-")
    if not _valid_name(name):
        return await send_message(ans, "✗ Invalid name.")
    s["info"] = await to_thread(gh.rename_repo, s["repo"], name)
    s["repo"] = s["info"]["full_name"]
    await send_message(ans, f"✓ Renamed to <code>{escape(name)}</code>.", _repo_btn(uid))


def _repo_btn(uid):
    b = ButtonMaker()
    b.data_button("↩ Repo menu", f"gh {uid} repomenu")
    return b.build_menu(1)


async def do_commit_msg(query):
    uid = query.from_user.id
    s = _s(uid)
    ans = await _ask(
        query,
        "✎ Send the commit message to use for all commits. It is saved and kept after restarts.\n"
        "Send <code>-</code> to reset to automatic messages.",
    )
    if not ans:
        return
    text = (ans.text or "").strip()
    if text == "-" or not text:
        s.pop("commit_msg", None)
        user_data.get(uid, {}).pop("GH_COMMIT_MSG", None)
    else:
        s["commit_msg"] = text[:200]
        update_user_ldata(uid, "GH_COMMIT_MSG", s["commit_msg"])
    await database.update_user_data(uid)
    await send_message(ans, "✓ Commit message updated.", _repo_btn(uid))


async def do_new_branch(query):
    uid = query.from_user.id
    s = _s(uid)
    ans = await _ask(query, f"⊕ Send the new branch name (created from <code>{escape(s['branch'])}</code>):")
    if not ans:
        return
    name = (ans.text or "").strip()
    if not fullmatch(r"[A-Za-z0-9._/\-]{1,100}", name):
        return await send_message(ans, "✗ Invalid branch name.")
    await to_thread(gh.create_branch, s["repo"], name, s["branch"])
    s["branch"] = name
    await send_message(ans, f"✓ Branch <code>{escape(name)}</code> created and selected.", _repo_btn(uid))


async def _send_archive(query, url, name):
    status = await send_message(query.message, "<i>Fetching archive...</i>")
    tmp = _workdir()
    try:
        dest = ospath.join(tmp, name)
        size = await to_thread(gh.fetch, url, dest, MAX_DL)
        await edit_message(status, "<i>Uploading to Telegram...</i>")
        await send_file(query.message, dest, caption=f"<code>{escape(name)}</code> · {_size(size)}")
        await delete_message(status)
    except Exception as e:
        await edit_message(status, f"✗ <code>{escape(_err(e))}</code>")
    finally:
        rmtree(tmp, ignore_errors=True)


async def do_get_zip(query):
    ans = await _ask(
        query,
        "⇩ Send a GitHub repo URL (optionally with <code>/tree/branch</code>) or a direct <b>.zip</b> link:",
    )
    if not ans:
        return
    try:
        url, name = await to_thread(gh.resolve_zip_url, (ans.text or "").strip())
    except Exception as e:
        return await send_message(ans, f"✗ <code>{escape(_err(e))}</code>")
    await _send_archive(query, url, name)


async def do_import(query):
    uid = query.from_user.id
    s = _s(uid)
    ans = await _ask(
        query,
        "⎘ Send a GitHub repo URL (optionally with <code>/tree/branch</code>) or a direct <b>.zip</b> link.\n"
        f"Contents will be committed to <code>{escape(s['repo'])}@{escape(s['branch'])}:/{escape(s.get('path', ''))}</code>",
    )
    if not ans:
        return
    status = await send_message(ans, "<i>Resolving link...</i>")
    tmp = _workdir()
    try:
        url, name = await to_thread(gh.resolve_zip_url, (ans.text or "").strip())
        await edit_message(status, "<i>Downloading...</i>")
        dest = ospath.join(tmp, "a.zip")
        await to_thread(gh.fetch, url, dest, MAX_ZIP)
        await edit_message(status, "<i>Pushing to GitHub...</i>")
        link, n, br = await to_thread(
            gh.push_zip, s["repo"], dest, s.get("path", ""), _msg(s, f"Import {name} via Telegram bot"), s["branch"]
        )
        await edit_message(
            status,
            f"✓ <b>Imported {n} files</b> to <code>{escape(br)}</code>\n<a href='{link}'>View commit</a>",
            _back_btn(uid),
        )
    except Exception as e:
        await edit_message(status, f"✗ <code>{escape(_err(e))}</code>")
    finally:
        rmtree(tmp, ignore_errors=True)


async def do_zip(client, query):
    uid = query.from_user.id
    s = _s(uid)
    ans = await _ask(
        query,
        f"⇧ Send a <b>.zip</b> (max {_size(MAX_ZIP)}). It will be committed to "
        f"<code>{escape(s['repo'])}@{escape(s['branch'])}:/{escape(s.get('path', ''))}</code> in one commit.",
        filters.document,
        180,
    )
    if not ans:
        return
    doc = ans.document
    if not (doc.file_name or "").lower().endswith(".zip"):
        return await send_message(ans, "✗ Please send a .zip file.")
    if (doc.file_size or 0) > MAX_ZIP:
        return await send_message(ans, "✗ ZIP too large.")
    status = await send_message(ans, "<i>Downloading...</i>")
    tmp = _workdir()
    try:
        zpath = await client.download_media(ans, file_name=ospath.join(tmp, "a.zip"))
        await edit_message(status, "<i>Pushing to GitHub...</i>")
        link, n, br = await to_thread(
            gh.push_zip, s["repo"], zpath, s.get("path", ""), _msg(s, f"Upload {doc.file_name} via Telegram bot"), s["branch"]
        )
        await edit_message(
            status,
            f"✓ <b>Pushed {n} files</b> to <code>{escape(br)}</code>\n<a href='{link}'>View commit</a>",
            _back_btn(uid),
        )
    except Exception as e:
        await edit_message(status, f"✗ <code>{escape(_err(e))}</code>")
    finally:
        rmtree(tmp, ignore_errors=True)


async def do_upload(client, query):
    uid = query.from_user.id
    s = _s(uid)
    prompt = "⇧ Send <b>files as Document</b>, one by one. /done when finished."
    ok = 0
    while True:
        ans = await _ask(query, prompt, filters.document | filters.text, 90)
        if not ans or (ans.text and ans.text.strip().lower() == "/done"):
            break
        if not ans.document:
            prompt = "Send a <b>Document</b> or /done."
            continue
        name = ans.document.file_name or "file"
        try:
            data = await _content(client, ans)
            path = f"{s.get('path', '')}/{name}".strip("/")
            act, _ = await to_thread(
                gh.put_file, s["repo"], path, data, _msg(s, f"Add {name} via Telegram bot"), s["branch"]
            )
            ok += 1
            prompt = f"✓ <code>{escape(name)}</code> {act}. Send next or /done."
        except Exception as e:
            prompt = f"✗ {escape(name)}: <code>{escape(_err(e))}</code>\nSend next or /done."
    await send_message(query.message, f"<b>Upload finished:</b> {ok} file(s).", _back_btn(uid))


async def do_new_file(client, query):
    uid = query.from_user.id
    s = _s(uid)
    a = await _ask(query, "✎ Send the <b>file name</b> (subfolders allowed, e.g. <code>src/app.py</code>):")
    if not a:
        return
    name = (a.text or "").strip().strip("/")
    c = await _ask(
        query,
        f"Send the content of <code>{escape(name)}</code> as text, or upload a file:",
        filters.text | filters.document,
    )
    if not c:
        return
    data = await _content(client, c)
    path = f"{s.get('path', '')}/{name}".strip("/")
    act, url = await to_thread(
        gh.put_file, s["repo"], path, data, _msg(s, f"Create {name} via Telegram bot"), s["branch"]
    )
    await send_message(c, f"✓ <code>{escape(path)}</code> {act}.\n<a href='{url}'>View commit</a>", _back_btn(uid))


async def do_edit(client, query):
    uid = query.from_user.id
    s = _s(uid)
    f = s["file"]
    c = await _ask(
        query,
        f"✎ Send the <b>new full content</b> for <code>{escape(f['name'])}</code> (text or file):",
        filters.text | filters.document,
    )
    if not c:
        return
    data = await _content(client, c)
    act, url = await to_thread(
        gh.put_file, s["repo"], f["path"], data, _msg(s, f"Update {f['name']} via Telegram bot"), s["branch"]
    )
    await send_message(c, f"✓ <code>{escape(f['path'])}</code> {act}.\n<a href='{url}'>View commit</a>", _back_btn(uid))


async def do_find_replace(query):
    uid = query.from_user.id
    s = _s(uid)
    f = s["file"]
    a = await _ask(query, "⇄ Send the text to <b>find</b>:")
    if not a:
        return
    b = await _ask(query, "Send the <b>replacement</b> text (send <code>-</code> to delete matches):")
    if not b:
        return
    raw = await to_thread(gh.get_file, s["repo"], f["sha"])
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return await send_message(b, "✗ Not a text file.")
    old, new = a.text, ("" if b.text == "-" else b.text)
    n = text.count(old)
    if not n:
        return await send_message(b, "▲ No match found.", _back_btn(uid))
    await to_thread(
        gh.put_file, s["repo"], f["path"], text.replace(old, new).encode(), _msg(s, f"Edit {f['name']} via Telegram bot"), s["branch"]
    )
    await send_message(b, f"✓ Replaced <b>{n}</b> occurrence(s).", _back_btn(uid))


def _dt(d):
    return d.strftime("%d %b %Y %H:%M") if d else "—"


def _run_sym(r):
    if r["status"] != "completed":
        return "◔"
    return {"success": "✓", "failure": "✗", "cancelled": "⊘"}.get(r["conclusion"], "·")


def _one_btn(uid, label, cb):
    b = ButtonMaker()
    b.data_button(label, f"gh {uid} {cb}")
    return b.build_menu(1)


async def show_settings(uid, msg):
    s = _s(uid)
    r = s["info"]
    b = ButtonMaker()
    b.data_button("✎ Description", f"gh {uid} desc")
    b.data_button("# Topics", f"gh {uid} top")
    b.data_button("⎇ Default Branch", f"gh {uid} dbr")
    b.data_button("↻ Rename", f"gh {uid} ren")
    b.data_button("◐ Visibility", f"gh {uid} vis")
    b.data_button("⌫ Delete Repo", f"gh {uid} delrepo", style=DANGER)
    b.data_button("Back", f"gh {uid} repomenu", position="footer")
    b.data_button("Close", f"gh {uid} close", position="footer", style=DANGER)
    text = (
        f"⌬ <b><u>Settings</u></b> · <code>{escape(r['full_name'])}</code>\n"
        f"┠ <b>Visibility:</b> {_vis(r['private'])}\n"
        f"┠ <b>Default Branch:</b> <code>{escape(r['branch'])}</code>\n"
        f"┖ <b>About:</b> {escape(r['desc']) or '—'}"
    )
    await edit_message(msg, text, b.build_menu(2))


async def show_default_picker(uid, msg):
    s = _s(uid)
    names = await to_thread(gh.list_branches, s["repo"])
    s["branches"] = names
    b = ButtonMaker()
    for i, n in enumerate(names):
        mark = "✓ " if n == s["info"]["branch"] else ""
        b.data_button(f"{mark}⎇ {n}", f"gh {uid} dbrs {i}")
    b.data_button("Back", f"gh {uid} set", position="footer")
    b.data_button("Close", f"gh {uid} close", position="footer", style=DANGER)
    await edit_message(msg, "⌬ <b><u>Select Default Branch</u></b>", b.build_menu(1))


async def do_description(query):
    uid = query.from_user.id
    s = _s(uid)
    ans = await _ask(query, "✎ Send the new repo <b>description</b>.\nSend <code>-</code> to clear it.")
    if not ans:
        return
    text = (ans.text or "").strip()
    s["info"] = await to_thread(gh.set_description, s["repo"], "" if text == "-" else text[:350])
    await send_message(ans, "✓ Description updated.", _one_btn(uid, "↩ Settings", "set"))


async def do_topics(query):
    uid = query.from_user.id
    s = _s(uid)
    current = await to_thread(gh.get_topics, s["repo"])
    ans = await _ask(
        query,
        f"# Current: <code>{escape(' '.join(current)) or 'none'}</code>\n"
        "Send new topics separated by space or comma (a-z, 0-9, hyphen).\nSend <code>-</code> to clear all.",
    )
    if not ans:
        return
    raw = (ans.text or "").strip()
    topics = [] if raw == "-" else [t for t in re_split(r"[,\s]+", raw.lower()) if t]
    if len(topics) > 20 or not all(fullmatch(r"[a-z0-9][a-z0-9\-]{0,49}", t) for t in topics):
        return await send_message(ans, "✗ Invalid topics (max 20, lowercase letters, digits, hyphens).")
    await to_thread(gh.set_topics, s["repo"], topics)
    await send_message(ans, f"✓ Topics: <code>{escape(' '.join(topics)) or 'none'}</code>", _one_btn(uid, "↩ Settings", "set"))


async def do_merge_branch(query):
    uid = query.from_user.id
    s = _s(uid)
    head, base = s["branch"], s["info"]["branch"]
    if head == base:
        return await send_message(query.message, "✗ Select a non-default branch first.")
    url = await to_thread(
        gh.merge_branch, s["repo"], base, head, _msg(s, f"Merge {head} into {base} via Telegram bot")
    )
    if url:
        text = f"✓ Merged <code>{escape(head)}</code> into <code>{escape(base)}</code>.\n<a href='{url}'>View commit</a>"
    else:
        text = "<i>Nothing to merge, already up to date.</i>"
    await send_message(query.message, text, _one_btn(uid, "↩ Branches", "br"))


async def show_prs(uid, msg):
    s = _s(uid)
    items = await to_thread(gh.list_prs, s["repo"])
    s["prs"] = items
    b = ButtonMaker()
    for i, p in enumerate(items):
        b.data_button(f"#{p['number']} {p['title'][:28]}", f"gh {uid} prs {i}")
    b.data_button("⊕ New PR", f"gh {uid} prnew", position="f_body")
    b.data_button("Back", f"gh {uid} repomenu", position="footer")
    b.data_button("Close", f"gh {uid} close", position="footer", style=DANGER)
    text = f"⌬ <b><u>Open Pull Requests</u></b> <i>({len(items)})</i>"
    if not items:
        text += "\n┖ <i>No open pull requests.</i>"
    await edit_message(msg, text, b.build_menu(1))


async def show_pr(uid, msg):
    p = _s(uid)["pr"]
    b = ButtonMaker()
    if p["state"] == "open":
        b.data_button("✓ Merge", f"gh {uid} prm merge")
        b.data_button("⇉ Squash", f"gh {uid} prm squash")
        b.data_button("⇢ Rebase", f"gh {uid} prm rebase")
        b.data_button("✗ Close PR", f"gh {uid} prcl", style=DANGER)
    b.url_button("Open on GitHub", p["url"], "footer")
    b.data_button("Back", f"gh {uid} pr", position="footer")
    mergeable = {True: "yes", False: "conflicts", None: "checking"}[p["mergeable"]]
    text = (
        f"⌬ <b>#{p['number']} {escape(p['title'])}</b>\n"
        f"┠ <b>State:</b> {p['state']}\n"
        f"┠ <b>Branches:</b> <code>{escape(p['head'])}</code> → <code>{escape(p['base'])}</code>\n"
        f"┠ <b>Author:</b> {escape(p['user'])}\n"
        f"┠ <b>Mergeable:</b> {mergeable}\n"
        f"┖ {escape(p['body'][:400]) or '—'}"
    )
    await edit_message(msg, text, b.build_menu(2))


async def do_new_pr(query):
    uid = query.from_user.id
    s = _s(uid)
    head, default = s["branch"], s["info"]["branch"]
    t = await _ask(query, f"⊕ Send the <b>PR title</b> (head: <code>{escape(head)}</code>):")
    if not t:
        return
    bq = await _ask(query, f"Send the <b>base branch</b> or <code>-</code> for <code>{escape(default)}</code>:")
    if not bq:
        return
    raw = (bq.text or "").strip()
    base = default if raw in ("", "-") else raw
    if base == head:
        return await send_message(bq, "✗ Head and base are the same branch.")
    d = await _ask(query, "Send the PR description or <code>-</code> to skip:")
    if not d:
        return
    body = "" if (d.text or "").strip() == "-" else d.text
    pr = await to_thread(gh.create_pr, s["repo"], (t.text or "").strip(), head, base, body)
    await send_message(
        d,
        f"✓ PR #{pr['number']} created.\n<a href='{pr['url']}'>Open on GitHub</a>",
        _one_btn(uid, "↩ Pull Requests", "pr"),
    )


async def show_releases(uid, msg):
    s = _s(uid)
    items = await to_thread(gh.list_releases, s["repo"])
    s["releases"] = items
    b = ButtonMaker()
    for i, r in enumerate(items):
        tag = r["tag"] + (" · pre" if r["pre"] else "") + (" · draft" if r["draft"] else "")
        b.data_button(tag, f"gh {uid} rels {i}")
    b.data_button("Back", f"gh {uid} repomenu", position="footer")
    b.data_button("Close", f"gh {uid} close", position="footer", style=DANGER)
    text = f"⌬ <b><u>Releases</u></b> <i>({len(items)})</i>"
    if not items:
        text += "\n┖ <i>No releases yet.</i>"
    await edit_message(msg, text, b.build_menu(1))


async def show_release(uid, msg, idx):
    s = _s(uid)
    r = await to_thread(gh.get_release, s["repo"], s["releases"][idx]["tag"])
    assets = "\n".join(
        f"  · {escape(a['name'])} ({_size(a['size'])}, {a['downloads']}↓)" for a in r["assets"][:10]
    ) or "  —"
    b = ButtonMaker()
    b.url_button("Open on GitHub", r["url"], "footer")
    b.data_button("Back", f"gh {uid} rel", position="footer")
    text = (
        f"⌬ <b>{escape(r['name'])}</b>\n"
        f"┠ <b>Tag:</b> <code>{escape(r['tag'])}</code>\n"
        f"┠ <b>Date:</b> {_dt(r['date'])}\n"
        f"┠ <b>Type:</b> {'pre-release' if r['pre'] else 'release'}{' (draft)' if r['draft'] else ''}\n"
        f"┠ <b>Assets:</b>\n{assets}\n"
        f"┖ {escape(r['body'][:500]) or '—'}"
    )
    await edit_message(msg, text, b.build_menu(1))


async def show_runs(uid, msg):
    s = _s(uid)
    items = await to_thread(gh.list_runs, s["repo"])
    s["runs"] = items
    b = ButtonMaker()
    for i, r in enumerate(items):
        b.data_button(f"{_run_sym(r)} {r['name'][:22]} #{r['number']}", f"gh {uid} acts {i}")
    b.data_button("Back", f"gh {uid} repomenu", position="footer")
    b.data_button("Close", f"gh {uid} close", position="footer", style=DANGER)
    text = f"⌬ <b><u>Workflow Runs</u></b> <i>({len(items)})</i>"
    if not items:
        text += "\n┖ <i>No workflow runs.</i>"
    await edit_message(msg, text, b.build_menu(1))


async def show_run(uid, msg, idx):
    s = _s(uid)
    r = s["runs"][idx]
    s["run"] = r
    b = ButtonMaker()
    b.data_button("↻ Re-run", f"gh {uid} rerun")
    b.url_button("Open on GitHub", r["url"], "footer")
    b.data_button("Back", f"gh {uid} act", position="footer")
    text = (
        f"⌬ <b>{escape(r['name'])}</b> #{r['number']}\n"
        f"┠ <b>Status:</b> {_run_sym(r)} {r['status']} · {r['conclusion'] or '—'}\n"
        f"┠ <b>Branch:</b> <code>{escape(r['branch'] or '—')}</code>\n"
        f"┠ <b>Event:</b> {r['event']}\n"
        f"┖ <b>Started:</b> {_dt(r['date'])}"
    )
    await edit_message(msg, text, b.build_menu(1))


async def show_ext(uid, target, edit):
    s = _s(uid)
    i = await to_thread(gh.ext_info, s["ext"])
    b = ButtonMaker()
    if i["starred"]:
        b.data_button("☆ Unstar", f"gh {uid} xunstar")
    else:
        b.data_button("★ Star", f"gh {uid} xstar")
    b.data_button("⑂ Fork", f"gh {uid} xfork")
    b.url_button("Open on GitHub", i["url"], "f_body")
    b.data_button("Home", f"gh {uid} home", position="footer")
    b.data_button("Close", f"gh {uid} close", position="footer", style=DANGER)
    text = (
        f"⌬ <b><u>{escape(i['full_name'])}</u></b>\n"
        f"┠ <b>Stars:</b> {i['stars']} · <b>Forks:</b> {i['forks']}\n"
        f"┖ {escape(i['desc']) or '—'}"
    )
    fn = edit_message if edit else send_message
    await fn(target, text, b.build_menu(2))


async def do_ext_repo(query):
    uid = query.from_user.id
    ans = await _ask(query, "★ Send a GitHub repo URL to star or fork:")
    if not ans:
        return
    name = gh.parse_repo(ans.text)
    if not name:
        return await send_message(ans, "✗ Not a valid GitHub repo URL.")
    _s(uid)["ext"] = name
    await show_ext(uid, ans, False)


async def do_ext_action(query, act):
    uid = query.from_user.id
    s = _s(uid)
    name = s.get("ext")
    if not name:
        return await show_home(uid, query.message)
    if act == "xfork":
        r = await to_thread(gh.fork_repo, name)
        return await send_message(
            query.message,
            f"✓ Forked to <code>{escape(r['full_name'])}</code>\n<a href='{r['url']}'>Open on GitHub</a>",
        )
    await to_thread(gh.set_star, name, act == "xstar")
    await show_ext(uid, query.message, True)


def _slug(stem):
    return re_sub(r"[^A-Za-z0-9._\-]", "-", stem).strip("-.")[:100] or "uploaded-project"


def _parse_target(text, file_name):
    parts = (text or "").split(None, 1)
    if not parts:
        return None, None
    path = parts[1].strip() if len(parts) > 1 else ""
    if not path:
        path = file_name
    elif path.endswith("/"):
        path += file_name
    return parts[0].strip(), path.lstrip("/")


def _result_buttons(uid, url):
    b = ButtonMaker()
    b.data_button("▸ Open Repo Menu", f"gh {uid} repomenu")
    b.url_button("Open on GitHub", url)
    return b.build_menu(2)


async def auto_zip(client, message):
    uid = message.from_user.id
    doc = message.document
    if (doc.file_size or 0) > MAX_ZIP:
        return await send_message(message, f"✗ ZIP too large (max {_size(MAX_ZIP)}).")
    stem = _slug(doc.file_name[:-4])
    reply = ReplyParameters(message_id=message.id)
    name, ans = None, None
    for _ in range(3):
        ans = await _ask_in(
            message.chat,
            uid,
            message,
            f"⌬ <b>New private repo</b> from <code>{escape(doc.file_name)}</code>\n"
            f"Send the repo name, or <code>-</code> to use <code>{escape(stem)}</code>:",
            filters.text,
            120,
            reply_parameters=reply,
        )
        if not ans:
            return
        raw = (ans.text or "").strip()
        cand = stem if raw == "-" else raw.replace(" ", "-")
        if not _valid_name(cand):
            await send_message(ans, "✗ Invalid name. Use letters, numbers and <code>-_.</code>")
            continue
        if await to_thread(gh.find_repo, cand):
            await send_message(ans, f"✗ <code>{escape(cand)}</code> already exists. Send another name.")
            continue
        name = cand
        break
    if not name:
        return await send_message(message, "<i>Too many invalid attempts. Send the ZIP again.</i>")

    status = await send_message(ans, "<i>Downloading...</i>")
    tmp = _workdir()
    info = None
    try:
        zpath = await client.download_media(message, file_name=ospath.join(tmp, "a.zip"))
        await edit_message(status, "<i>Creating private repo...</i>")
        info = await to_thread(gh.create_repo, name, True)
        await edit_message(status, "<i>Pushing files...</i>")
        s = _s(uid)
        link, n, br = await to_thread(
            gh.push_zip,
            info["full_name"],
            zpath,
            "",
            _msg(s, f"Initial commit from {doc.file_name} via Telegram bot"),
            info["branch"],
        )
        s.update(info=info, repo=info["full_name"], path="", page=0, branch=br)
        await edit_message(
            status,
            f"✓ <b>{n} files</b> pushed to ◉ <code>{escape(info['full_name'])}</code>\n"
            f"<a href='{link}'>View commit</a>",
            _result_buttons(uid, info["url"]),
        )
    except Exception as e:
        extra = f"\n<i>Repo <code>{escape(info['full_name'])}</code> was created.</i>" if info else ""
        await edit_message(status, f"✗ <code>{escape(_err(e))}</code>{extra}")
    finally:
        rmtree(tmp, ignore_errors=True)


async def auto_choose(message):
    uid = message.from_user.id
    doc = message.document
    if (doc.file_size or 0) > MAX_FILE:
        return await send_message(message, f"✗ File too large (max {_size(MAX_FILE)}).")
    PENDING[(uid, message.id)] = message
    b = ButtonMaker()
    b.data_button("▸ Existing Repo", f"gh {uid} au e {message.id}")
    b.data_button("⊕ New Repo", f"gh {uid} au n {message.id}")
    b.data_button("Cancel", f"gh {uid} au x {message.id}", style=DANGER)
    await send_message(
        message,
        f"⌬ <b>Push <code>{escape(doc.file_name or 'file')}</code> to GitHub</b>\n┖ Choose a target:",
        b.build_menu(2),
    )


async def do_auto_choice(client, query, args):
    uid = query.from_user.id
    mode, mid = args[0], int(args[1])
    fmsg = PENDING.get((uid, mid))
    if not fmsg:
        return await edit_message(query.message, "<i>Expired. Send the file again.</i>")
    if mode == "x":
        PENDING.pop((uid, mid), None)
        return await delete_message(query.message)
    new = mode == "n"
    file_name = fmsg.document.file_name or "file"
    target = "new repo name" if new else "existing repo"
    ans = await _ask_in(
        query.message.chat,
        uid,
        query.message,
        f"{'⊕' if new else '▸'} Send <code>{target} path</code>\n"
        f"Example: <code>my-repo src/{escape(file_name)}</code>\n"
        "Path is optional and defaults to the file name at the root. "
        "A path ending with <code>/</code> keeps the file name."
        + ("" if new else "\nUse <code>repo@branch</code> to target a branch."),
        filters.text,
        120,
        reply_parameters=ReplyParameters(message_id=fmsg.id),
    )
    if not ans:
        return
    status = await send_message(ans, "<i>Working...</i>")
    try:
        repo, path = _parse_target(ans.text, file_name)
        if not repo or ".." in path.split("/"):
            raise ValueError("Invalid repo or path.")
        branch = None
        if not new and "@" in repo:
            repo, branch = repo.split("@", 1)
        data = await _content(client, fmsg)
        if new:
            if not _valid_name(repo):
                raise ValueError("Invalid repo name.")
            if await to_thread(gh.find_repo, repo):
                raise ValueError(f"{repo} already exists. Use Existing Repo instead.")
            info = await to_thread(gh.create_repo, repo, True)
            branch = await to_thread(gh.ensure_branch, info["full_name"], info["branch"])
        else:
            info = await to_thread(gh.find_repo, repo)
            if not info:
                raise ValueError(f"Repository {repo} not found.")
            branch = branch or info["branch"]
        s = _s(uid)
        act, url = await to_thread(
            gh.put_file, info["full_name"], path, data, _msg(s, f"Add {path} via Telegram bot"), branch
        )
        s.update(info=info, repo=info["full_name"], path="", page=0, branch=branch)
        PENDING.pop((uid, mid), None)
        await edit_message(
            status,
            f"✓ <code>{escape(path)}</code> {act} in {_vis(info['private'])} "
            f"<code>{escape(info['full_name'])}@{escape(branch)}</code>\n<a href='{url}'>View commit</a>",
            _result_buttons(uid, info["url"]),
        )
    except Exception as e:
        await edit_message(status, f"✗ <code>{escape(_err(e))}</code>")


@new_task
async def github_auto(client, message):
    uid = message.from_user.id
    if uid in ACTIVE or (message.caption or "").startswith("/"):
        return
    if not _ready():
        return await send_message(message, "▲ <i>GITHUB_PAT is not set. Add it from /bsetting.</i>")
    _busy(uid, 1)
    try:
        if (message.document.file_name or "").lower().endswith(".zip"):
            await auto_zip(client, message)
        else:
            await auto_choose(message)
    except Exception as e:
        LOGGER.error(f"gh_manager auto: {e}", exc_info=True)
        await send_message(message, f"✗ <code>{escape(_err(e))}</code>")
    finally:
        _busy(uid, -1)


@new_task
async def github_cmd(_, message):
    await show_home(message.from_user.id, message, edit=False)


@new_task
async def github_cb(client, query):
    uid = query.from_user.id
    _busy(uid, 1)
    try:
        await _github_cb(client, query)
    finally:
        _busy(uid, -1)


async def _github_cb(client, query):
    data = query.data.split()
    uid = query.from_user.id
    if len(data) < 3 or data[1] != str(uid):
        return await query.answer("Not Yours!", show_alert=True)
    act, args = data[2], data[3:]
    msg, s = query.message, _s(uid)
    await query.answer()
    try:
        if act == "close":
            return await delete_message(msg.reply_to_message, msg)
        if act == "home" or not _ready():
            return await show_home(uid, msg)
        if act == "au":
            return await do_auto_choice(client, query, args)
        if act == "acc":
            i = await to_thread(gh.verify)
            b = ButtonMaker()
            b.data_button("Back", f"gh {uid} home")
            return await edit_message(
                msg,
                f"⌬ <b><u>Account</u></b>\n┠ <b>Login:</b> <code>{escape(i['login'])}</code>\n"
                f"┠ <b>Name:</b> {escape(i['name']) or '—'}\n┠ <b>Public repos:</b> {i['public_repos']}\n"
                f"┖ <b>Private repos:</b> {i['private_repos']}",
                b.build_menu(1),
            )
        if act == "getzip":
            return await do_get_zip(query)
        if act == "repos":
            return await show_repos(uid, msg, int(args[0]))
        if act == "newrepo":
            return await do_new_repo(query)
        if act == "mk":
            name = s.pop("new_name", None)
            if not name:
                return await show_home(uid, msg)
            await edit_message(msg, "<i>Creating repo...</i>")
            s["info"] = await to_thread(gh.create_repo, name, args[0] == "1")
            s.update(repo=s["info"]["full_name"], path="", page=0, branch=s["info"]["branch"])
            return await show_repo(uid, msg)
        if act == "repo":
            s["info"] = s["repos"][int(args[0])]
            s.update(repo=s["info"]["full_name"], path="", page=0, branch=s["info"]["branch"])
            return await show_repo(uid, msg)

        if act == "xrepo":
            return await do_ext_repo(query)
        if act in ("xstar", "xunstar", "xfork"):
            return await do_ext_action(query, act)

        if not s.get("repo"):
            return await show_repos(uid, msg, 0)

        if act == "repomenu":
            return await show_repo(uid, msg)
        if act == "set":
            return await show_settings(uid, msg)
        if act == "desc":
            return await do_description(query)
        if act == "top":
            return await do_topics(query)
        if act == "dbr":
            return await show_default_picker(uid, msg)
        if act == "dbrs":
            s["info"] = await to_thread(gh.set_default_branch, s["repo"], s["branches"][int(args[0])])
            return await show_settings(uid, msg)
        if act == "bmerge":
            return await do_merge_branch(query)
        if act == "bdel":
            if s["branch"] == s["info"]["branch"]:
                return await send_message(msg, "✗ The default branch cannot be deleted.")
            b = ButtonMaker()
            b.data_button("Yes, delete", f"gh {uid} bdelok", style=DANGER)
            b.data_button("No", f"gh {uid} br")
            return await edit_message(
                msg, f"▲ Delete branch <code>{escape(s['branch'])}</code>?", b.build_menu(2)
            )
        if act == "bdelok":
            await to_thread(gh.delete_branch, s["repo"], s["branch"])
            s["branch"] = s["info"]["branch"]
            s.update(path="", page=0)
            return await show_branches(uid, msg)
        if act == "pr":
            return await show_prs(uid, msg)
        if act == "prs":
            s["pr"] = await to_thread(gh.get_pr, s["repo"], s["prs"][int(args[0])]["number"])
            return await show_pr(uid, msg)
        if act == "prnew":
            return await do_new_pr(query)
        if act == "prm":
            pr = s["pr"]
            ok, info = await to_thread(gh.merge_pr, s["repo"], pr["number"], args[0], s.get("commit_msg", ""))
            await send_message(msg, f"{'✓' if ok else '✗'} <code>{escape(str(info))}</code>")
            return await show_prs(uid, msg)
        if act == "prcl":
            await to_thread(gh.close_pr, s["repo"], s["pr"]["number"])
            return await show_prs(uid, msg)
        if act == "rel":
            return await show_releases(uid, msg)
        if act == "rels":
            return await show_release(uid, msg, int(args[0]))
        if act == "act":
            return await show_runs(uid, msg)
        if act == "acts":
            return await show_run(uid, msg, int(args[0]))
        if act == "rerun":
            ok = await to_thread(gh.rerun_run, s["repo"], s["run"]["id"])
            await send_message(msg, "✓ Re-run requested." if ok else "✗ Re-run failed.")
            return await show_runs(uid, msg)
        if act == "br":
            return await show_branches(uid, msg)
        if act == "brs":
            s["branch"] = s["branches"][int(args[0])]
            s.update(path="", page=0)
            return await show_repo(uid, msg)
        if act == "brnew":
            return await do_new_branch(query)
        if act == "cm":
            return await do_commit_msg(query)
        if act == "ren":
            return await do_rename(query)
        if act == "vis":
            if s["info"]["private"]:
                b = ButtonMaker()
                b.data_button("Yes, make public", f"gh {uid} visok", style=DANGER)
                b.data_button("No", f"gh {uid} repomenu")
                return await edit_message(
                    msg,
                    f"▲ Make <code>{escape(s['repo'])}</code> <b>public</b>? Everyone will be able to see its code.",
                    b.build_menu(2),
                )
            s["info"] = await to_thread(gh.set_visibility, s["repo"], True)
            return await show_repo(uid, msg)
        if act == "visok":
            s["info"] = await to_thread(gh.set_visibility, s["repo"], False)
            return await show_repo(uid, msg)
        if act == "dlz":
            url = await to_thread(gh.archive_link, s["repo"], s["branch"])
            name = f"{s['info']['name']}-{s['branch'].replace('/', '-')}.zip"
            return await _send_archive(query, url, name)
        if act == "ls":
            a = args[0] if args else "c"
            if a == "r":
                s["path"], s["page"] = "", 0
            elif a == "u":
                s["path"], s["page"] = "/".join(s.get("path", "").split("/")[:-1]), 0
            elif a[0] == "i":
                s["path"], s["page"] = s["items"][int(a[1:])]["path"], 0
            elif a[0] == "p":
                s["page"] = int(a[1:])
            return await show_dir(uid, msg)
        if act == "file":
            s["file"] = s["items"][int(args[0])]
            return await show_file(uid, msg)
        if act == "zip":
            return await do_zip(client, query)
        if act == "imp":
            return await do_import(query)
        if act == "up":
            return await do_upload(client, query)
        if act == "nf":
            return await do_new_file(client, query)
        if act == "delrepo":
            a = await _ask(
                query,
                f"▲ Type <code>{escape(s['info']['name'])}</code> to confirm deletion (needs <code>delete_repo</code> scope):",
            )
            if a and (a.text or "").strip() == s["info"]["name"]:
                await to_thread(gh.delete_repo, s["repo"])
                s.pop("repo", None)
                return await send_message(a, "✓ Repo deleted.")
            return
        if not s.get("file"):
            return await show_dir(uid, msg)

        f = s["file"]
        if act == "view":
            raw = await to_thread(gh.get_file, s["repo"], f["sha"])
            try:
                text = raw.decode("utf-8")
                if len(text) <= 3500:
                    return await send_message(msg, f"<pre>{escape(text) or ' '}</pre>")
            except UnicodeDecodeError:
                pass
            return await send_file(msg, _named(raw, f["name"]), caption=f["name"])
        if act == "dl":
            raw = await to_thread(gh.get_file, s["repo"], f["sha"])
            return await send_file(msg, _named(raw, f["name"]), caption=f["path"])
        if act == "edit":
            return await do_edit(client, query)
        if act == "fr":
            return await do_find_replace(query)
        if act == "del":
            b = ButtonMaker()
            b.data_button("Yes, delete", f"gh {uid} delok", style=DANGER)
            b.data_button("No", f"gh {uid} file {s['items'].index(f)}")
            return await edit_message(msg, f"Delete <code>{escape(f['path'])}</code>?", b.build_menu(2))
        if act == "delok":
            await to_thread(
                gh.delete_file, s["repo"], f["path"], _msg(s, f"Delete {f['name']} via Telegram bot"), s["branch"]
            )
            s.pop("file", None)
            return await show_dir(uid, msg)
    except Exception as e:
        LOGGER.error(f"gh_manager: {e}", exc_info=True)
        await send_message(msg, f"✗ <code>{escape(_err(e))}</code>")
