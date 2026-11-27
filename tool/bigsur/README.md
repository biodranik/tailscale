# Headless Tailscale for Intel macOS Big Sur

Put Go 1.24.13 on your `PATH` and run the build from the repository root.

```sh
python3 tool/bigsur/build.py
```

The script needs Git, Python 3.8 or newer, and access to the Go module proxy or a populated module cache. It builds `cmd/tailscale` and `cmd/tailscaled` for `darwin/amd64` with the baseline Intel instruction set. On macOS it ad-hoc signs both executables. The archive in `dist/` includes both binaries and license files.

The port keeps the native macOS tunnel and routing, direct UDP, NAT traversal, DERP fallback, MagicDNS, Tailnet Lock, and local socket user checks. macOS Remote Login and Screen Sharing can use the tunnel. Tailscale SSH, Serve, Funnel, subnet routing, exit nodes, the userspace networking stack, and client auto-update are omitted.

## Test on Big Sur

Use the Mac console or another working connection to stop any running `tailscaled`. For a foreground daemon, press Ctrl-C. For a daemon installed with `install-system-daemon`, run `sudo launchctl unload /Library/LaunchDaemons/com.tailscale.tailscaled.plist`. If keeping an existing enrollment, back up its state directory while the daemon is stopped. The default directory is `/Library/Tailscale`. Preserve any custom state flags you used with the previous binary.

Extract the archive, enter its directory, and run `sudo ./tailscaled` in the foreground. Use a second terminal in the same directory to connect and get the Mac's Tailscale IP.

```sh
sudo ./tailscale up
./tailscale status
./tailscale ip -4
```

From a permitted peer, test the Mac's Tailscale IP with `ssh user@IP` or Finder's **Connect to Server** using `vnc://IP`. Enable the corresponding service under **System Preferences → Sharing** on the Big Sur Mac.

## Maintaining the port

`tailscale.patch` adapts newer Go syntax and standard library calls in a temporary copy of the working tree. `go124.mod` and `go124.sum` pin the dependencies for this build. The builder checks the upstream WireGuard revision and archive checksum and uses its original Darwin source. Building without cgo omits the optional macOS machine-certificate signing integration.

`go124-x509.patch` applies the Go project's eMudhra public-key blocklist to both certificate verification paths used on macOS. The patch is applied through a compiler overlay. Go 1.24 is outside upstream security support, so subsequent Go and dependency fixes need separate review. [Go's incident report](https://go.dev/blog/emudhra-incident)
