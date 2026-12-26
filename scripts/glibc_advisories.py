"""Compare official glibc advisory fixes with recorded embedded-object inputs."""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import time
import urllib.error
import urllib.parse
import urllib.request

# Official glibc repository only. HEAD is resolved once; all content reads use
# immutable commits/blob identities. TLS certificate verification stays enabled.
UPSTREAM = "https://sourceware.org/git/"
SHA = r"[0-9a-f]{40}"
ADVISORY = r"GLIBC-SA-[0-9]{4}-[0-9]{4}"
RELEASES = [f"2.{n}" for n in range(17, 45)]
ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "qualification/glibc-advisories.json"
TITLE = "glibc embedded-object security advisory review"
MARKER = "<!-- glibc-provider-advisories -->"


def upstream_url(**params):
    return UPSTREAM + "?" + urllib.parse.urlencode({"p": "glibc.git", **params})


class OfficialRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        if parsed.scheme != "https" or parsed.netloc != "sourceware.org":
            raise ValueError("Refusing redirect away from official HTTPS source")
        return super().redirect_request(request, fp, code, msg, headers, newurl)


class Sourceware:
    def __init__(self, cache=None):
        self.cache = cache
        self.opener = urllib.request.build_opener(OfficialRedirects())

    def get(self, *, mutable=False, **params):
        url = upstream_url(**params)
        cache = self.cache / hashlib.sha256(url.encode()).hexdigest() if self.cache else None
        if cache and not mutable and cache.exists():
            return cache.read_bytes()
        for attempt in range(5):
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "rustcommons-glibc-advisories"})
                with self.opener.open(request, timeout=30) as response:
                    data = response.read(4 * 1024 * 1024 + 1)
                if len(data) > 4 * 1024 * 1024:
                    raise ValueError("Upstream response exceeds 4 MiB")
                break
            except urllib.error.HTTPError as error:
                if error.code != 429 or attempt == 4:
                    raise
                time.sleep(2 ** attempt)
        time.sleep(0.3)  # Be courteous to Sourceware's read-only gitweb service.
        if cache and not mutable:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_bytes(data)
        return data

    def head(self):
        page = self.get(a="commit", h="HEAD", mutable=True).decode()
        match = re.search(r'<td>commit</td><td class="sha1">(' + SHA + r')</td>', page)
        if not match:
            raise ValueError("Cannot resolve upstream HEAD")
        return match[1]

    def tree(self, revision):
        parser = AdvisoryTree()
        parser.feed(self.get(a="tree", f="advisories", hb=revision).decode())
        if not parser.blobs:
            raise ValueError("No upstream advisories found; refusing empty scan")
        return parser.blobs

    def advisory(self, name, blob, revision):
        data = self.get(a="blob_plain", f=f"advisories/{name}", hb=revision)
        identity = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if identity != blob:
            raise ValueError(f"Advisory blob identity differs: {name}")
        return data.decode()

    def changed_files(self, commit):
        patch = self.get(a="commitdiff_plain", h=commit).decode()
        return patch_files(patch, commit)


class AdvisoryTree(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blobs = {}

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        query = urllib.parse.urlparse(dict(attrs).get("href", "")).query.replace(";", "&")
        params = urllib.parse.parse_qs(query)
        path = params.get("f", [""])[0]
        if params.get("a") != ["blob"] or not path.startswith("advisories/GLIBC-SA-"):
            return
        name, blob = path.removeprefix("advisories/"), params.get("h", [""])[0]
        if not re.fullmatch(ADVISORY, name) or not re.fullmatch(SHA, blob):
            raise ValueError("Malformed upstream advisory tree entry")
        if name in self.blobs and self.blobs[name] != blob:
            raise ValueError("Conflicting upstream advisory entries")
        self.blobs[name] = blob


def source_path(path):
    if not path or path.startswith("/") or ".." in PurePosixPath(path).parts or "\\" in path:
        raise ValueError(f"Invalid source path: {path!r}")
    return path


def patch_files(patch, commit):
    if not re.fullmatch(SHA, commit):
        raise ValueError("Fix commit must be a full SHA")
    header = re.search(r"^X-Git-Url: (.+)$", patch, re.M)
    if not header or urllib.parse.parse_qs(
            urllib.parse.urlsplit(header[1]).query.replace(";", "&")).get("h") != [commit]:
        raise ValueError(f"Unresolved fix commit: {commit}")
    files = set()
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            match = re.fullmatch(r"diff --git a/(\S+) b/(\S+)", line)
            if not match or '"' in line:
                raise ValueError("Unsupported diff path syntax; manual review required")
            files.update(source_path(p) for p in match.groups())
        if line.startswith(("diff --cc ", "diff --combined ")):
            raise ValueError("Merge diff needs manual review")
    if not files:
        raise ValueError(f"No changed files resolved for {commit}")
    return sorted(files)


def parse_advisory(name, text):
    if not re.fullmatch(ADVISORY, name) or not text.strip() or text.lstrip().startswith("<"):
        raise ValueError("Malformed advisory identity or text")
    tags = {}
    for line in text.splitlines():
        match = re.match(r"^(CVE-Id|Public-Date|Rejected-Date|Vulnerable-Commit|Fix-Commit):\s*(.*)$", line)
        if match:
            tags.setdefault(match[1], []).append(match[2])
    cves = tags.get("CVE-Id", [])
    if not cves or any(not re.fullmatch(r"CVE-[0-9]{4}-[0-9]{4,}", cve) for cve in cves):
        raise ValueError(f"Missing/invalid CVE in {name}")
    for date_tag in ("Public-Date", "Rejected-Date"):
        values = tags.get(date_tag, [])
        if (date_tag == "Public-Date" and len(values) != 1) or len(values) > 1:
            raise ValueError(f"Invalid {date_tag} in {name}")
        for value in values:
            datetime.strptime(value, "%Y-%m-%d")

    def commits(tag):
        result = []
        for value in tags.get(tag, []):
            match = re.fullmatch(r"(" + SHA + r") \(([a-zA-Z0-9.\-]+)\)", value)
            if not match:
                raise ValueError(f"Malformed {tag} in {name}")
            result.append({"commit": match[1], "version": match[2]})
        return result

    fixes = commits("Fix-Commit")
    return {"id": name, "cves": sorted(set(cves)), "title": text.splitlines()[0],
            "public_date": tags["Public-Date"][0],
            "rejected_date": next(iter(tags.get("Rejected-Date", [])), None),
            "affected_versions": commits("Vulnerable-Commit"),
            "fix_commits": fixes, "fixed_versions": sorted({f["version"] for f in fixes})}


def table(path, columns):
    rows = csv.DictReader(io.StringIO(path.read_text()), delimiter="\t")
    if rows.fieldnames != columns:
        raise ValueError(f"Unexpected table columns: {path}")
    result = list(rows)
    if not result or any(None in row or any(value is None for value in row.values()) for row in result):
        raise ValueError(f"Empty/malformed table: {path}")
    return result


def input_index(data, releases=RELEASES):
    index, digest = {}, hashlib.sha256()
    for release in releases:
        directory = data / release
        for name in ("objects.tsv", "inputs.tsv", "files.tsv"):
            path = directory / name
            digest.update(f"{release}/{name}\0".encode() + path.read_bytes())
        objects = table(directory / "objects.tsv", ["target", "member", "object", "kind", "directory", "command"])
        expected = {"crt1.o", "crti.o", "crtn.o", "libc_nonshared.a"}
        if tuple(map(int, release.split("."))) < (2, 28):
            expected.add("libpthread_nonshared.a")
        if {row["target"] for row in objects} != expected:
            raise ValueError(f"Unexpected embedded targets in {release}")
        compiles = {}
        for row in objects:
            if row["kind"] not in {"compile", "relocatable"}:
                raise ValueError("Unknown object kind")
            if row["kind"] == "compile":
                compiles.setdefault(row["object"], set()).add(row["target"])
        files = {(r["class"], r["path"]): r["sha256"] for r in
                 table(directory / "files.tsv", ["class", "path", "sha256", "size"])}
        seen = set()
        for row in table(directory / "inputs.tsv", ["object", "class", "path", "sha256"]):
            if row["object"] not in compiles or files.get((row["class"], row["path"])) != row["sha256"]:
                raise ValueError(f"Unmapped object input in {release}")
            if row["class"] == "archive":
                seen.add(row["object"])
                for target in compiles[row["object"]]:
                    index.setdefault(source_path(row["path"]), set()).add((release, target, row["object"]))
        if seen != set(compiles):
            raise ValueError(f"Missing archive inputs in {release}")
    return index, digest.hexdigest()


def classify(advisory, changes, index):
    matches = {}
    for fix in advisory["fix_commits"]:
        for path in changes[fix["commit"]]:
            for release, target, obj in index.get(path, []):
                matches.setdefault((path, target, obj), set()).add(release)
    advisory["matches"] = [dict(source=path, target=target, object=obj,
                                 releases=sorted(releases, key=lambda r: tuple(map(int, r.split('.')))))
                           for (path, target, obj), releases in sorted(matches.items())]
    advisory["verdict"] = "embedded" if matches else "runtime-only"
    return advisory


def scan(source, data, baseline, checked_on):
    index, inputs_sha256 = input_index(data)
    revision = source.head()
    blobs = source.tree(revision)
    old = {a["id"]: a for a in baseline.get("advisories", [])}
    changes = dict(baseline.get("commit_files", {}))
    same_inputs = baseline.get("inputs_sha256") == inputs_sha256
    records, pending = [], []
    for name, blob in sorted(blobs.items()):
        previous = old.get(name)
        if previous and previous["advisory_blob"] == blob and same_inputs:
            records.append(previous)
            continue
        advisory = parse_advisory(name, source.advisory(name, blob, revision))
        advisory.update(advisory_blob=blob, checked_on=checked_on)
        if not advisory["fix_commits"]:
            review = baseline.get("manual_reviews", {}).get(name, {})
            if review.get("advisory_blob") == blob and review.get("verdict") == "runtime-only" and review.get("reason"):
                advisory.update(verdict="runtime-only", matches=[], manual_review=review["reason"])
            elif advisory["rejected_date"]:
                advisory.update(verdict="runtime-only", matches=[],
                                manual_review="Upstream rejected advisory; no fix commits published.")
            else:
                advisory.update(verdict=None, matches=[], error="No upstream Fix-Commit tags; manual review required")
        else:
            for fix in advisory["fix_commits"]:
                sha = fix["commit"]
                if sha not in changes:
                    changes[sha] = source.changed_files(sha)
            classify(advisory, changes, index)
        records.append(advisory)
        pending.append(advisory)
    removed = sorted(set(old) - set(blobs))
    if removed:
        raise ValueError(f"Upstream removed recorded advisories: {removed}")
    result = {"schema": 1, "upstream": UPSTREAM, "upstream_commit": revision,
              "checked_on": checked_on, "releases": RELEASES, "inputs_sha256": inputs_sha256,
              "manual_reviews": baseline.get("manual_reviews", {}),
              "advisories": records, "commit_files": dict(sorted(changes.items()))}
    return result, pending


def report_body(result, pending):
    lines = [MARKER, "# glibc advisory review", "", "Unrecorded or changed advisory assessments (a PR must record the review):", "",
             f"Upstream snapshot: `{result['upstream_commit']}`; checked {result['checked_on']}.",
             "Scope: recorded x86_64 startup/nonshared object inputs for glibc 2.17–2.44, including recorded compile headers.", ""]
    for advisory in pending:
        verdict = advisory["verdict"]
        label = "EMBEDDED — ACTION REQUIRED" if verdict == "embedded" else "runtime-only" if verdict else "UNRESOLVED — REVIEW REQUIRED"
        lines += [f"## {advisory['id']}: {label}", ", ".join(advisory["cves"]), "",
                  f"[Official advisory]({upstream_url(a='blob_plain', f='advisories/' + advisory['id'], hb=result['upstream_commit'])})", ""]
        if verdict == "embedded":
            lines += ["Assess affected versions, rebuild providers, add release notes and publish a user advisory after owner authorization.", ""]
        if advisory.get("error"):
            lines += [advisory["error"], ""]
        if advisory.get("manual_review"):
            lines += [advisory["manual_review"], ""]
        lines += ["Vulnerable version labels: " + ", ".join(v["version"] for v in advisory["affected_versions"]),
                  "Fixes: " + ", ".join(f"`{f['commit']}` ({f['version']})" for f in advisory["fix_commits"]), ""]
        for match in advisory["matches"]:
            lines.append(f"- `{match['source']}` → `{match['target']}` / `{match['object']}`; releases {', '.join(match['releases'])}")
        lines.append("")
    lines += ["`embedded` is a conservative source-file overlap, not proof of exploitability in every matched release.",
              "`runtime-only` means no recorded input overlap; patch target-system libc.so/ld.so through the distro.",
              "No provider, package or release was changed by this check."]
    body = "\n".join(lines) + "\n"
    if len(body) > 60000:
        raise ValueError("Issue report exceeds GitHub size budget; manual review required")
    return body


def github(method, repo, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(f"https://api.github.com/repos/{repo}/{path}", data=data, method=method,
                                     headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                                              "Accept": "application/vnd.github+json", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def publish_issue(repo, body):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not body.startswith(MARKER + "\n"):
        raise ValueError("Invalid repository or report marker")
    found = []
    for page in range(1, 101):
        issues = github("GET", repo, f"issues?state=all&per_page=100&page={page}")
        found += [i for i in issues if "pull_request" not in i and i["title"] == TITLE
                  and i["user"]["login"] == "github-actions[bot]" and (i.get("body") or "").startswith(MARKER)]
        if len(issues) < 100:
            break
    else:
        raise ValueError("Issue listing exceeded pagination limit")
    if len(found) > 1:
        raise ValueError("Multiple advisory tracking issues; refusing duplicate update")
    if found:
        github("PATCH", repo, f"issues/{found[0]['number']}", {"body": body, "state": "open"})
    else:
        github("POST", repo, "issues", {"title": TITLE, "body": body})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["check", "seed", "issue"])
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--repo")
    args = parser.parse_args()
    if args.operation == "issue":
        publish_issue(args.repo, args.report.read_text())
        return
    baseline = json.loads(args.baseline.read_text()) if args.baseline.exists() else {}
    result, pending = scan(Sourceware(args.cache), ROOT / "data", baseline,
                           datetime.now(timezone.utc).date().isoformat())
    if args.operation == "seed":
        if any(a["verdict"] is None for a in result["advisories"]):
            raise ValueError("Unresolved advisories cannot enter the reviewed baseline")
        args.baseline.write_text(json.dumps(result, indent=2) + "\n")
    if args.report:
        args.report.write_text(report_body(result, pending) if pending else "")
    print(json.dumps({"advisories": len(result["advisories"]), "pending": len(pending),
                      "embedded": [a["id"] for a in result["advisories"] if a["verdict"] == "embedded"],
                      "upstream_commit": result["upstream_commit"]}, indent=2))


if __name__ == "__main__":
    main()
