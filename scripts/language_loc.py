"""Count programming-language code lines in owned public repository snapshots."""

from collections import Counter
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory


TOKEI_VERSION = "15.0.0"
CACHE_SCHEMA_VERSION = 1
COUNT_POLICY_VERSION = 3

# Tokei labels for source code. Documentation, markup, and data/config stay out.
LANGUAGE_ALIASES = {
    name: name
    for name in (
        "Assembly", "Batch", "C", "C#", "C++", "Clojure", "COBOL", "D", "Dart",
        "Elixir", "Elm", "Erlang", "F#", "GDScript", "Go", "Haskell", "Java",
        "JavaScript", "Julia", "Kotlin", "Lua", "Nim", "Objective-C",
        "Objective-C++", "OCaml", "Perl", "PHP", "PowerShell", "Python", "R",
        "Racket", "Ruby", "Rust", "Scala", "Scheme", "Shell", "SQL", "Swift",
        "TypeScript", "VB6/VBA", "VBScript", "Visual Basic", "Zig",
    )
}
LANGUAGE_ALIASES.update({
    "Ark TypeScript": "TypeScript",
    "C Shell": "Shell",
    "Fish": "Shell",
    "FORTRAN Legacy": "Fortran",
    "FORTRAN Modern": "Fortran",
    "JSX": "JavaScript",
    "Korn shell": "Shell",
    "Nushell": "Shell",
    "TSX": "TypeScript",
    "Zsh": "Shell",
})
PROGRAMMING_LANGUAGES = frozenset(LANGUAGE_ALIASES.values())
LATEX_CLASS = re.compile(r"^[ \t]*\\(?:NeedsTeXFormat|ProvidesClass)\s*\{", re.MULTILINE)


@dataclass(frozen=True)
class RepoSnapshot:
    repo_id: str
    name_with_owner: str
    clone_url: str
    default_branch: str | None
    commit_oid: str | None
    tree_oid: str | None

    @classmethod
    def from_graphql(cls, repository):
        name = repository["nameWithOwner"]
        branch = repository["defaultBranchRef"]
        if repository["isEmpty"]:
            branch_name = commit_oid = tree_oid = None
        else:
            target = branch["target"] if branch else None
            if not target or not target.get("oid") or not (target.get("tree") or {}).get("oid"):
                raise ValueError(f"Missing default branch commit or tree for {name}")
            branch_name = branch["name"]
            commit_oid = target["oid"]
            tree_oid = target["tree"]["oid"]
        return cls(
            repository["id"], name, f"{repository['url']}.git", branch_name, commit_oid, tree_oid,
        )


@dataclass(frozen=True)
class LanguageStat:
    name: str
    code_lines: int
    share: float


def run(*command, cwd=None, env=None):
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True)
    if result.returncode:
        details = result.stderr.decode(errors="replace").strip()
        raise RuntimeError(f"{command[0]} exited with status {result.returncode}: {details}")
    return result


def run_git(*command, cwd=None):
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_COUNT": "0",
    }
    for key in ("GIT_CONFIG_PARAMETERS", "GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(key, None)
    return run(
        "git", "-c", "core.symlinks=true", "-c", "core.autocrlf=false",
        *command, cwd=cwd, env=env,
    )


def checkout_snapshot(repo: RepoSnapshot, destination: Path):
    run_git("init", "--quiet", "--template=", destination)
    run_git(
        "fetch", "--quiet", "--no-tags", "--depth=1", repo.clone_url, repo.commit_oid,
        cwd=destination,
    )
    run_git("checkout", "--quiet", "--detach", "FETCH_HEAD", cwd=destination)
    revision = run_git("rev-parse", "HEAD", "HEAD^{tree}", cwd=destination)
    if revision.stdout.decode().splitlines() != [repo.commit_oid, repo.tree_oid]:
        raise RuntimeError(f"Checkout does not match the inventory tree for {repo.default_branch}")


def notebook_code(path: Path) -> str | None:
    try:
        notebook = json.loads(path.read_text(encoding="utf-8-sig"))
        metadata = notebook.get("metadata", {})
        kernel = metadata.get("kernelspec", {})
        languages = {
            name.casefold()
            for name in (kernel.get("language"), metadata.get("language_info", {}).get("name"))
            if name
        }
        if not languages:
            languages.add(kernel.get("name", "").casefold())
        if languages - {"python", "python2", "python3"}:
            detected = ", ".join(sorted(languages)) or "unknown"
            print(
                f"Skipping notebook {path}: kernel {detected} is outside the Python counting policy",
                file=sys.stderr,
            )
            return None

        cells = notebook["cells"]
        if not isinstance(cells, list):
            raise ValueError("cells must be an array")
        sources = []
        for cell in cells:
            if cell["cell_type"] != "code":
                continue
            source = cell["source"]
            if isinstance(source, list) and all(isinstance(line, str) for line in source):
                source = "".join(source)
            if not isinstance(source, str):
                raise ValueError("code cell source must be a string or an array of strings")
            sources.append(source)
        return "\n".join(sources) if sources else None
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
        raise ValueError(f"Unable to count notebook {path}: {error}") from error


def scan_code_lines(checkout: Path, tokei: str) -> dict[str, int]:
    checkout = checkout.resolve()
    with TemporaryDirectory(prefix="profile-notebooks-") as temporary:
        notebook_dir = Path(temporary)
        notebooks = run_git("ls-files", "-z", "--", ":(icase)*.ipynb", cwd=checkout)
        for index, filename in enumerate(filter(None, notebooks.stdout.split(b"\0"))):
            path = checkout / os.fsdecode(filename)
            if path.is_symlink():
                continue
            source = notebook_code(path)
            if source is not None:
                (notebook_dir / f"{index}.py").write_text(source, encoding="utf-8")

        # Tokei reads its configuration from these locations and the working directory.
        tokei_env = {**os.environ, "HOME": temporary, "XDG_CONFIG_HOME": temporary}
        result = run(
            tokei, "--streaming", "json", "--no-ignore", "--hidden",
            "--exclude", ".git", "--exclude", "*.[iI][pP][yY][nN][bB]",
            checkout, notebook_dir, cwd=notebook_dir, env=tokei_env,
        )
        if result.stderr:
            details = result.stderr.decode(errors="replace").strip()
            raise RuntimeError(f"Tokei reported a scan error: {details}")

        counts = Counter()
        for line in result.stdout.splitlines():
            record = json.loads(line)
            language = LANGUAGE_ALIASES.get(record["language"])
            if language is None:
                continue
            report = record["stats"]
            code_lines = report["stats"]["code"]
            if type(code_lines) is not int or code_lines < 0:
                raise ValueError(f"Invalid Tokei code count for {report['name']}")
            path = Path(report["name"])
            if language == "VB6/VBA" and path.suffix.casefold() == ".cls" and LATEX_CLASS.search(
                path.read_text(encoding="utf-8-sig", errors="replace")
            ):
                continue
            if code_lines:
                counts[language] += code_lines
        return dict(counts)


def load_cache(path: Path, versions: dict) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("versions") != versions:
        return None
    entries = data.get("repositories")
    return entries if isinstance(entries, dict) else None


def cached_counts(entry, tree_oid: str | None) -> dict[str, int] | None:
    if not isinstance(entry, dict) or "tree_oid" not in entry or entry["tree_oid"] != tree_oid:
        return None
    counts = entry.get("code_lines_by_language")
    if not isinstance(counts, dict) or any(
        name not in PROGRAMMING_LANGUAGES or type(value) is not int or value <= 0
        for name, value in counts.items()
    ):
        return None
    if tree_oid is None and counts:
        return None
    return counts


def save_cache(path: Path, versions: dict, entries: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    output = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(output.name)
    try:
        with output:
            json.dump({"versions": versions, "repositories": entries}, output, sort_keys=True)
            output.write("\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def collect_code_lines(repositories: list[RepoSnapshot], cache_path: Path) -> dict[str, int]:
    tokei = os.environ.get("TOKEI", "tokei")
    version = run(tokei, "--version").stdout.decode().strip()
    if version.split()[:2] != ["tokei", TOKEI_VERSION]:
        raise RuntimeError(f"Expected Tokei {TOKEI_VERSION}. Found {version}")
    versions = {"cache": CACHE_SCHEMA_VERSION, "tokei": TOKEI_VERSION, "policy": COUNT_POLICY_VERSION}
    restored = load_cache(cache_path, versions)
    previous = restored or {}
    current = {}
    totals = Counter()
    for repo in repositories:
        counts = cached_counts(previous.get(repo.repo_id), repo.tree_oid)
        if counts is None:
            counts = {}
            if repo.commit_oid is not None:
                try:
                    with TemporaryDirectory(prefix="profile-repo-") as temporary:
                        checkout = Path(temporary)
                        checkout_snapshot(repo, checkout)
                        counts = scan_code_lines(checkout, tokei)
                except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
                    raise RuntimeError(f"Unable to count {repo.name_with_owner}: {error}") from error
        current[repo.repo_id] = {"tree_oid": repo.tree_oid, "code_lines_by_language": counts}
        totals.update(counts)

    if current != restored:
        save_cache(cache_path, versions, current)
    return dict(totals)


def summarize_languages(counts: dict[str, int]) -> tuple[LanguageStat, ...]:
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    total = sum(counts.values())
    if not total:
        return ()

    selected = ranked[:5]
    if len(ranked) > 5:
        selected.append(("Other", sum(count for _, count in ranked[5:])))
    selected.sort(key=lambda item: (-item[1], item[0]))

    tenths, remainders = zip(*(divmod(count * 1000, total) for _, count in selected))
    shares = list(tenths)
    remainder_order = sorted(range(len(selected)), key=remainders.__getitem__, reverse=True)
    for index in remainder_order[:1000 - sum(shares)]:
        shares[index] += 1

    return tuple(
        LanguageStat(name, count, share / 10)
        for (name, count), share in zip(selected, shares)
    )
