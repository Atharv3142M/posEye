/**
 * posEye Offline Draco Decoder Path Resolver
 * Resolves local bundled Draco assets deterministically across:
 * - Packaged Electron application (poseye://app/draco/)
 * - Vite Development server (http://127.0.0.1:5173/draco/)
 * - File protocol and nested application routes
 */

/**
 * Returns a fully qualified, deterministic decoder URL with trailing slash.
 * Avoids relative path ambiguities under nested routes and prevents accidental requests to backend API.
 */
export function resolveDracoDecoderPath(): string {
  if (typeof window === "undefined" || !window.location) {
    return "draco/";
  }

  const { protocol, host, pathname } = window.location;

  // 1. Packaged Electron custom scheme
  if (protocol === "poseye:") {
    return "poseye://app/draco/";
  }

  // 2. Direct file URL execution (e.g. tests or standalone builds)
  if (protocol === "file:") {
    const dir = pathname.substring(0, pathname.lastIndexOf("/") + 1);
    return `${protocol}//${dir}draco/`;
  }

  // 3. Vite development server (http://127.0.0.1:5173 or http://localhost:5173)
  if (protocol.startsWith("http")) {
    return `${protocol}//${host}/draco/`;
  }

  // Fallback to relative
  return "draco/";
}
