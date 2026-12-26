"""Read-only Fix 07 documentation checks; requires installed full companion environment and Node 22+."""
import json
from pathlib import Path
import re
import runpy
import shlex
import subprocess

ROOT = Path(__file__).resolve().parent.parent


def need(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    backend = runpy.run_path(str(ROOT / "supervoid-backend/src/supervoid_engine_backend/portal_catalogue.py"))
    frontend = ROOT / "supervoid-frontend/src/supervoid/catalogue.ts"
    data = json.loads(subprocess.check_output(
        ["node", "--experimental-strip-types", "--input-type=module", "-e",
         "import {pathToFileURL} from 'node:url'; "
         "const {default:c}=await import(pathToFileURL(process.argv[1]).href); "
         "console.log(JSON.stringify(c));", str(frontend)],
        text=True, encoding="utf-8",
    ))
    slugs = ("getting-started", "installation", "integration", "reporting", "knowledge")
    need(tuple(g["slug"] for g in data["guides"]) == slugs, "guide order")
    need(data["guides"] == [backend["guide"](s) for s in slugs], "portal guide content drift")
    need(backend["guides"]()["items"] == [
        {k: v for k, v in g.items() if k != "paragraphs"} for g in data["guides"]
    ], "guide index drift")
    for key, function in (("packages", "package_catalogue"), ("knowledge", "knowledge_catalogue"), ("status", "status")):
        need(data[key] == backend[function](), key + " catalogue drift")
    need(data["status"]["execution_authorized"] is False and
         data["status"]["publication_authorized"] is False and
         data["status"]["actual_security_verdict"] is None, "release boundary")
    need(data["packages"]["registry_deployed"] is False and all(
        p["download_url"] is None and p["installation_authorized"] is False
        for p in data["packages"]["items"]), "registry boundary")
    print("PORTAL GUIDE AND CATALOGUE PARITY: 5 guides PASS")

    from supervoid_engine_local.cli import parser as offline_parser
    from supervoid_engine_dev.cli import parser as dev_parser
    commands = 0
    for guide in data["guides"]:
        for p in guide["paragraphs"]:
            if p.startswith("Command: supervoid-offline "):
                arguments = shlex.split(p.removeprefix("Command: supervoid-offline "))
                # PORT is a guide placeholder. Use a valid integer for syntax checking.
                offline_parser().parse_args([("38769" if value == "PORT" else value) for value in arguments])
                commands += 1
            need("https://" not in p, "unexpected live URL")
    need(commands == 9, "documented offline command inventory")
    for args in (["init", "--build-context", "PATH"], ["start"], ["status"], ["open"], ["login"], ["logout"], ["stop"], ["versions"], ["catalog"], ["auth", "configure"], ["--adk", "SOURCE", "qualify-fixtures"]):
        dev_parser().parse_args(args)
    for args in (["pack-runtime", "--build-context", "BUILD", "--output", "RUNTIME.zip"],
                 ["verify-runtime", "--runtime-bundle", "RUNTIME.zip", "--runtime-sha256", "AUDITED_DIGEST"],
                 ["init", "--runtime-bundle", "RUNTIME.zip", "--runtime-sha256", "AUDITED_DIGEST"]):
        dev_parser().parse_args(args)
    print(f"CLI SYNTAX: {commands} portal offline examples and 14 lifecycle/transport examples PASS")

    docs = [ROOT / "README.md", *(ROOT / "docs").glob("*.md")]
    links = 0
    for doc in docs:
        content = doc.read_text(encoding="utf-8")
        # PowerShell casts inside complete fenced examples are not Markdown links.
        content = re.sub(r"(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*$", "", content)
        for target in re.findall(r"\]\(([^)]+)\)", content):
            path = target.split("#", 1)[0]
            if not path or "://" in path:
                continue
            resolved = (doc.parent / path).resolve()
            need(resolved.is_relative_to(ROOT) and resolved.is_file(), f"broken documentation link: {doc.name}: {target}")
            links += 1
    need(links > 20, "unexpected guide link count")
    print(f"ROOT DOCUMENTATION LINKS: {links} PASS")
    print("DOCUMENTATION CHECK PASS; no native execution or deployment claim")


if __name__ == "__main__":
    main()
