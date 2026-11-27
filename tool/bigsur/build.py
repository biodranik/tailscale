#!/usr/bin/env python3
"""Build the headless Intel Big Sur client with an unmodified Go 1.24.13 installation."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile


PORT = Path(__file__).resolve().parent
REPO = PORT.parent.parent
WIREGUARD = "github.com/tailscale/wireguard-go"
WIREGUARD_VERSION = "v0.0.0-20261121000637-a8c4fbf26d6c"
WIREGUARD_ZIP_SHA256 = "d7d31da7677c1d49ee3655d0e6ced1462ff0b3922b02425ede3dc11fdb60a495"
FEATURES = "osrouter,nattraversal,dns,unixsocketidentity,ipnbus,health,tailnetlock,bakedroots"


def stage_source(src):
    # Use the working copies of tracked files, including local edits.
    pin = [WIREGUARD, WIREGUARD_VERSION]
    if not any(line.split()[:2] == pin for line in (REPO / "go.mod").read_text().splitlines()):
        raise SystemExit("Upstream WireGuard revision changed. Update the Big Sur dependency pin.")
    files = subprocess.check_output(["git", "ls-files", "-z"], cwd=REPO)
    for name in files.split(b"\0"):
        if not name:
            continue
        path = Path(os.fsdecode(name))
        source = REPO / path
        if source.is_file() or source.is_symlink():
            (src / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, src / path, follow_symlinks=False)
    # The port itself may still be untracked in a developer checkout.
    shutil.copytree(PORT / "go124compat", src / "tool/bigsur/go124compat", dirs_exist_ok=True)
    subprocess.run(["git", "apply", str(PORT / "tailscale.patch")], cwd=src, check=True)
    shutil.copyfile(PORT / "go124.mod", src / "go.mod")
    shutil.copyfile(PORT / "go124.sum", src / "go.sum")


def stage_wireguard(src, env):
    # Go downloads and authenticates the archive, then reports the upstream
    # module's Go 1.26 floor. The Darwin packages build with the port's pins.
    revision = WIREGUARD + "@" + WIREGUARD_VERSION
    download = subprocess.run(["go", "mod", "download", "-json", revision],
                              cwd=src, env=env, stdout=subprocess.PIPE, text=True)
    info = json.loads(download.stdout)
    if download.returncode and not info.get("Error", "").startswith(revision + " requires go >="):
        raise SystemExit(info.get("Error", "WireGuard module download failed"))
    archive = Path(info["Zip"])
    if hashlib.sha256(archive.read_bytes()).hexdigest() != WIREGUARD_ZIP_SHA256:
        raise SystemExit("Unexpected WireGuard module archive checksum")
    with zipfile.ZipFile(archive) as z:
        z.extractall(src.parent / "modules")
    wg = src / "wireguard-bigsur"
    (src.parent / "modules" / revision).rename(wg)
    # The main module pins the dependencies used by the WireGuard Darwin code.
    (wg / "go.mod").write_text("module " + WIREGUARD + "\n\ngo 1.24.13\n")
    return wg


def x509_overlay(work, goroot):
    # Apply the Go upstream distrust fix without modifying the installed SDK.
    overlay = work / "goroot-overlay"
    replace = {}
    for file in ("verify.go", "root_darwin.go"):
        path = Path("src/crypto/x509") / file
        (overlay / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(goroot / path, overlay / path)
        replace[str(goroot / path)] = str(overlay / path)
    subprocess.run(["git", "apply", str(PORT / "go124-x509.patch")], cwd=overlay, check=True)
    path = work / "overlay.json"
    path.write_text(json.dumps({"Replace": replace}))
    return path


def version_stamps(work, src, env):
    tool = work / "mkversion"
    subprocess.run(["go", "build", "-mod=readonly", "-o", str(tool), "./cmd/mkversion"],
                   cwd=src, env=env, check=True)
    output = subprocess.check_output([str(tool)], cwd=REPO, env=env, text=True)
    fields = dict(line.split("=", 1) for line in output.splitlines())
    return [json.loads(fields[k]) for k in ("VERSION_SHORT", "VERSION_LONG", "VERSION_GIT_HASH")]


def build(work):
    env = dict(os.environ, GOTOOLCHAIN="local", GOWORK="off", CGO_ENABLED="0")
    for key in ("GOARCH", "GOOS"):
        env.pop(key, None)
    goversion, goroot = subprocess.check_output(
        ["go", "env", "GOVERSION", "GOROOT"], cwd=work, env=env, text=True).splitlines()
    if goversion != "go1.24.13":
        raise SystemExit("Put Go 1.24.13 on PATH to build the Big Sur port (found " + goversion + ")")
    src = work / "tailscale"
    stage_source(src)
    wg = stage_wireguard(src, env)
    overlay = x509_overlay(work, Path(goroot))
    tags = subprocess.check_output(["go", "run", "-mod=readonly", "./cmd/featuretags",
                                    "--min", "--add=" + FEATURES], cwd=src, env=env, text=True).strip()
    version, long_version, revision = version_stamps(work, src, env)
    name = "tailscale-" + version + "-" + revision[:9] + "-bigsur-x86_64"
    out = work / name
    out.mkdir()
    stamps = ("-X tailscale.com/version.shortStamp=" + version +
              " -X tailscale.com/version.longStamp=" + long_version + "-bigsur" +
              " -X tailscale.com/version.gitCommitStamp=" + revision)
    target = dict(env, GOOS="darwin", GOARCH="amd64", GOAMD64="v1")
    subprocess.run(["go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false",
                    "-overlay=" + str(overlay), "-tags=" + tags, "-ldflags=" + stamps,
                    "-o", str(out) + "/", "./cmd/tailscale", "./cmd/tailscaled"],
                   cwd=src, env=target, check=True)
    if sys.platform == "darwin":
        for binary in ("tailscale", "tailscaled"):
            subprocess.run(["codesign", "--sign", "-", "--timestamp=none", str(out / binary)], check=True)
            subprocess.run(["codesign", "--verify", "--strict", str(out / binary)], check=True)
    shutil.copyfile(src / "LICENSE", out / "LICENSE")
    shutil.copyfile(Path(goroot) / "LICENSE", out / "LICENSE-Go")
    shutil.copyfile(wg / "LICENSE", out / "LICENSE-wireguard-go")
    dist = REPO / "dist"
    dist.mkdir(exist_ok=True)
    archive = dist / (name + ".tar.gz")
    with tempfile.TemporaryDirectory(dir=dist) as staging:
        tmp = Path(staging) / archive.name
        with tarfile.open(tmp, "w:gz") as tar:
            tar.add(out, arcname=name)
        tmp.replace(archive)
    print(archive)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="tailscale-bigsur-") as temp:
        build(Path(temp).resolve())
