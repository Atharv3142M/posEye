# Security Policy

posEye takes the security of its desktop application, data isolation, and processing pipeline seriously.

---

## 1. Supported Versions

Security updates and patches are actively provided for the following versions:

| Version | Supported | Status |
| :--- | :---: | :--- |
| `1.1.0` | **Yes** | Latest stable release (unsigned installer) |
| `1.0.1` | **Yes** | Previous stable release (unsigned installer) |
| `1.0.0` | No | Superseded by 1.0.1 and 1.1.0; update to the latest stable release |
| `0.x` and `1.0.0-rc.*` | **No** | Update to the latest stable release |

---

## 2. Reporting a Vulnerability

If you discover a security vulnerability or potential threat in posEye, please report it responsibly:

- **Preferred Method:** Use GitHub's **Private Vulnerability Reporting** feature:
  Navigate to [Security Advisories](https://github.com/Atharv3142M/posEye/security/advisories) -> **Report a vulnerability**.
- Do not open a public issue for a vulnerability.

### Please Include:
- A clear description of the vulnerability.
- Steps to reproduce or proof-of-concept payload (e.g. a malformed `.SRT` or corrupted video container).
- Potential impact on the host system or local processing.

### Response Timelines:
- **Initial Acknowledgement:** Within 48 hours.
- **Triage & Assessment:** Within 5 business days.
- **Patch Release:** As soon as a verified fix is available.

Please do not disclose security vulnerabilities publicly in GitHub Issues or public forums before a fix has been released.

---

## 3. Architecture & Security Considerations

posEye is designed with an offline-first, local-isolation security architecture:

1. **Loopback-Only Host Binding:**
   - Both the Python Orchestrator API (`http://127.0.0.1:8765`) and the NodeODM Docker container (`http://127.0.0.1:3000`) bind exclusively to loopback addresses (`127.0.0.1`), preventing external network access to the processing pipeline.
2. **Session-Scoped Bearer Tokens:**
   - The Orchestrator requires a dynamic session bearer token (`DT_API_TOKEN`) passed via HTTP `Authorization: Bearer <token>` or WebSocket subprotocol `['poseye-auth.<token>']`. Query-string tokens are rejected.
  - The Orchestrator refuses to start without `DT_API_TOKEN`. For local development and tests only, `DT_ALLOW_UNAUTHENTICATED=1` starts it without one, and only on a loopback `DT_HOST`.
3. **Privileged Scheme & CORS Isolation:**
   - Packaged Electron runs under the privileged `poseye://app` origin. FastAPI CORS strictly restricts origins to `poseye://app` and development ports (`http://127.0.0.1:5173`, `http://localhost:5173`). Preflight and requests from external web origins, `null`, or unknown origins are rejected.
4. **IPC Sender Verification & Filesystem Confinement:**
   - IPC handlers verify that invocations originate from the main top-level application frame (`validateSender()`). The renderer runs in the Chromium sandbox and has no file-reading IPC; exports go through a native save dialog.
5. **Archive Security (Zip-Slip Mitigation):**
   - Archive extraction routines normalize canonical file paths, immediately rejecting directory traversal attempts (`..`), absolute paths, UNC shares, and decompression bombs.
6. **Zero External Cloud Telemetry:**
   - Drone imagery, GPS coordinates, and 3D models are processed strictly on local hardware and never transmitted to external servers. Crash logs written to disk automatically sanitize Bearer tokens and confidential paths.
7. **Container Sandboxing:**
   - Heavy photogrammetry computations (OpenSfM, OpenMVS) execute inside an isolated Docker container, shielding the host operating system from untrusted image processing workloads.