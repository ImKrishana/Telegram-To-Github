from base64 import b64decode, b64encode
from pathlib import PurePosixPath
from re import match
from time import sleep
from zipfile import ZipFile

from github import Auth, Github, GithubException, InputGitTreeElement
from niquests import get as rget

from ..core.config_manager import Config

MAX_ZIP_FILES = 3000
MAX_ZIP_TOTAL = 200 * 1024 * 1024
INLINE_LIMIT = 200 * 1024
JUNK = {".DS_Store", "Thumbs.db"}
REPO_URL_RE = r"^(?:https?://)?(?:www\.)?github\.com/([\w.\-]+)/([\w.\-]+?)(?:\.git)?(?:/tree/(.+?))?/?$"


def _gh():
    return Github(auth=Auth.Token(str(Config.GITHUB_PAT).strip()), per_page=50)


def _clean(path):
    return (path or "").strip().strip("/")


def _kw(branch):
    return {"branch": branch} if branch else {}


def _repo_dict(r):
    return {
        "full_name": r.full_name,
        "name": r.name,
        "private": r.private,
        "branch": r.default_branch,
        "desc": r.description or "",
        "url": r.html_url,
    }


def verify():
    u = _gh().get_user()
    return {
        "login": u.login,
        "name": u.name or "",
        "public_repos": u.public_repos,
        "private_repos": u.total_private_repos,
    }


def list_repos(page, per_page):
    repos = _gh().get_user().get_repos(sort="updated", affiliation="owner")
    total = repos.totalCount
    items = [_repo_dict(r) for r in repos[page * per_page : (page + 1) * per_page]]
    return items, total


def create_repo(name, private=True, description=""):
    repo = _gh().get_user().create_repo(
        name=name,
        private=private,
        description=description or "Created via Telegram bot",
        auto_init=True,
    )
    return _repo_dict(repo)


def rename_repo(full_name, new_name):
    repo = _gh().get_repo(full_name)
    repo.edit(name=new_name)
    return _repo_dict(repo)


def set_visibility(full_name, private):
    repo = _gh().get_repo(full_name)
    repo.edit(private=private)
    return _repo_dict(repo)


def delete_repo(full_name):
    _gh().get_repo(full_name).delete()


def list_branches(full_name, limit=30):
    repo = _gh().get_repo(full_name)
    return [b.name for b in repo.get_branches()[:limit]]


def create_branch(full_name, name, source):
    repo = _gh().get_repo(full_name)
    sha = repo.get_branch(source).commit.sha
    repo.create_git_ref(f"refs/heads/{name}", sha)


def list_dir(full_name, path="", branch=None):
    repo = _gh().get_repo(full_name)
    try:
        content = repo.get_contents(_clean(path), ref=branch) if branch else repo.get_contents(_clean(path))
    except GithubException as e:
        if e.status == 404:
            return []
        raise
    if not isinstance(content, list):
        content = [content]
    out = [
        {"name": c.name, "path": c.path, "type": c.type, "size": c.size, "sha": c.sha}
        for c in content
    ]
    out.sort(key=lambda x: (x["type"] != "dir", x["name"].lower()))
    return out


def get_file(full_name, sha):
    blob = _gh().get_repo(full_name).get_git_blob(sha)
    return b64decode(blob.content)


def put_file(full_name, path, data, message, branch=None):
    repo = _gh().get_repo(full_name)
    path = _clean(path)
    try:
        cur = repo.get_contents(path, ref=branch) if branch else repo.get_contents(path)
        if isinstance(cur, list):
            raise ValueError("That path is a folder, not a file.")
        res = repo.update_file(path, message, data, cur.sha, **_kw(branch))
        action = "updated"
    except GithubException as e:
        if e.status != 404:
            raise
        res = repo.create_file(path, message, data, **_kw(branch))
        action = "created"
    return action, res["commit"].html_url


def delete_file(full_name, path, message, branch=None):
    repo = _gh().get_repo(full_name)
    cur = repo.get_contents(_clean(path), ref=branch) if branch else repo.get_contents(_clean(path))
    repo.delete_file(cur.path, message, cur.sha, **_kw(branch))


def archive_link(full_name, ref=None):
    repo = _gh().get_repo(full_name)
    return repo.get_archive_link("zipball", ref or repo.default_branch)


def resolve_zip_url(url):
    url = url.strip()
    m = match(REPO_URL_RE, url)
    if m:
        owner, name, ref = m.groups()
        repo = _gh().get_repo(f"{owner}/{name}")
        ref = ref or repo.default_branch
        return repo.get_archive_link("zipball", ref), f"{name}-{ref.replace('/', '-')}.zip"
    if url.lower().startswith(("http://", "https://")) and url.lower().split("?")[0].endswith(".zip"):
        return url, url.split("?")[0].rstrip("/").split("/")[-1]
    raise ValueError("Send a GitHub repo URL or a direct .zip link.")


def fetch(url, dest, limit):
    size = 0
    resp = rget(url, stream=True, timeout=60)
    try:
        resp.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in resp.iter_content(65536):
                size += len(chunk)
                if size > limit:
                    raise ValueError("Archive exceeds the size limit.")
                f.write(chunk)
    finally:
        resp.close()
    return size


def _read_zip(zip_path):
    entries = []
    with ZipFile(zip_path) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_ZIP_FILES:
            raise ValueError(f"Too many files (max {MAX_ZIP_FILES}).")
        if sum(i.file_size for i in infos) > MAX_ZIP_TOTAL:
            raise ValueError("ZIP is too large when extracted (max 200 MB).")
        for i in infos:
            parts = PurePosixPath(i.filename.replace("\\", "/")).parts
            if not parts or parts[0] == "/" or ".." in parts:
                continue
            if parts[0] == "__MACOSX" or ".git" in parts or parts[-1] in JUNK:
                continue
            entries.append((list(parts), i))
        if not entries:
            raise ValueError("ZIP is empty (or only junk files).")
        roots = {p[0] for p, _ in entries}
        if len(roots) == 1 and all(len(p) > 1 for p, _ in entries):
            entries = [(p[1:], i) for p, i in entries]
        return {"/".join(p): zf.read(i) for p, i in entries}


def _ensure_branch(repo, branch):
    branch = branch or repo.default_branch or "main"
    for _ in range(3):
        try:
            repo.get_branch(branch)
            return branch
        except GithubException:
            sleep(1)
    repo.create_file(".gitkeep", "Initial commit", "", branch=branch)
    return branch


def ensure_branch(full_name, branch=None):
    return _ensure_branch(_gh().get_repo(full_name), branch)


def find_repo(name):
    g = _gh()
    try:
        repo = g.get_repo(name) if "/" in name else g.get_user().get_repo(name)
    except GithubException as e:
        if e.status == 404:
            return None
        raise
    return _repo_dict(repo)


def push_zip(full_name, zip_path, subdir="", message="Upload via Telegram bot", branch=None):
    files = _read_zip(zip_path)
    repo = _gh().get_repo(full_name)
    branch = _ensure_branch(repo, branch)
    prefix = _clean(subdir)
    prefix = prefix + "/" if prefix else ""

    ref = repo.get_git_ref(f"heads/{branch}")
    base_sha = ref.object.sha
    base_tree = repo.get_git_tree(base_sha)
    parent = repo.get_git_commit(base_sha)

    elements = []
    for rel, data in files.items():
        text = None
        if data and len(data) <= INLINE_LIMIT:
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                pass
        if text is not None:
            elements.append(InputGitTreeElement(prefix + rel, "100644", "blob", content=text))
        else:
            blob = repo.create_git_blob(b64encode(data).decode("ascii"), "base64")
            elements.append(InputGitTreeElement(prefix + rel, "100644", "blob", sha=blob.sha))

    tree = repo.create_git_tree(elements, base_tree)
    commit = repo.create_git_commit(message, tree, [parent])
    ref.edit(commit.sha)
    return commit.html_url, len(files), branch


def set_description(full_name, description):
    repo = _gh().get_repo(full_name)
    repo.edit(description=description)
    return _repo_dict(repo)


def get_topics(full_name):
    return _gh().get_repo(full_name).get_topics()


def set_topics(full_name, topics):
    _gh().get_repo(full_name).replace_topics(topics)
    return topics


def set_default_branch(full_name, branch):
    repo = _gh().get_repo(full_name)
    repo.edit(default_branch=branch)
    return _repo_dict(repo)


def delete_branch(full_name, name):
    repo = _gh().get_repo(full_name)
    if name == repo.default_branch:
        raise ValueError("Default branch cannot be deleted.")
    repo.get_git_ref(f"heads/{name}").delete()


def merge_branch(full_name, base, head, message):
    commit = _gh().get_repo(full_name).merge(base, head, message)
    return commit.html_url if commit else None


def _pr_dict(p):
    return {
        "number": p.number,
        "title": p.title,
        "head": p.head.ref,
        "base": p.base.ref,
        "user": p.user.login if p.user else "",
        "state": "merged" if p.merged else p.state,
        "mergeable": p.mergeable,
        "url": p.html_url,
        "body": p.body or "",
    }


def list_prs(full_name, limit=12):
    repo = _gh().get_repo(full_name)
    pulls = repo.get_pulls(state="open", sort="updated", direction="desc")
    return [
        {"number": p.number, "title": p.title, "head": p.head.ref, "base": p.base.ref}
        for p in pulls[:limit]
    ]


def get_pr(full_name, number):
    return _pr_dict(_gh().get_repo(full_name).get_pull(number))


def create_pr(full_name, title, head, base, body=""):
    pr = _gh().get_repo(full_name).create_pull(title=title, body=body, head=head, base=base)
    return _pr_dict(pr)


def merge_pr(full_name, number, method, message=""):
    pr = _gh().get_repo(full_name).get_pull(number)
    kw = {"commit_message": message} if message else {}
    res = pr.merge(merge_method=method, **kw)
    return res.merged, res.message


def close_pr(full_name, number):
    _gh().get_repo(full_name).get_pull(number).edit(state="closed")


def _release_dict(r, with_assets=False):
    out = {
        "tag": r.tag_name,
        "name": r.title or r.tag_name,
        "pre": r.prerelease,
        "draft": r.draft,
        "date": r.published_at or r.created_at,
        "url": r.html_url,
        "body": r.body or "",
    }
    if with_assets:
        out["assets"] = [
            {"name": a.name, "size": a.size, "downloads": a.download_count}
            for a in r.get_assets()
        ]
    return out


def list_releases(full_name, limit=10):
    return [_release_dict(r) for r in _gh().get_repo(full_name).get_releases()[:limit]]


def get_release(full_name, tag):
    return _release_dict(_gh().get_repo(full_name).get_release(tag), True)


def list_runs(full_name, limit=10):
    runs = _gh().get_repo(full_name).get_workflow_runs()[:limit]
    return [
        {
            "id": r.id,
            "name": r.name or getattr(r, "display_title", "") or "workflow",
            "number": r.run_number,
            "status": r.status,
            "conclusion": r.conclusion,
            "branch": r.head_branch,
            "event": r.event,
            "date": r.created_at,
            "url": r.html_url,
        }
        for r in runs
    ]


def rerun_run(full_name, run_id):
    return _gh().get_repo(full_name).get_workflow_run(run_id).rerun()


def parse_repo(url):
    m = match(REPO_URL_RE, (url or "").strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def ext_info(full_name):
    g = _gh()
    repo = g.get_repo(full_name)
    return {
        "full_name": repo.full_name,
        "desc": repo.description or "",
        "stars": repo.stargazers_count,
        "forks": repo.forks_count,
        "url": repo.html_url,
        "starred": g.get_user().has_in_starred(repo),
    }


def set_star(full_name, on):
    g = _gh()
    user, repo = g.get_user(), g.get_repo(full_name)
    if on:
        user.add_to_starred(repo)
    else:
        user.remove_from_starred(repo)


def fork_repo(full_name):
    g = _gh()
    return _repo_dict(g.get_user().create_fork(g.get_repo(full_name)))
