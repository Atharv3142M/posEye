/** Viewer keys that are not already used by the 3D view (R) or the map tools (Esc, Enter, Backspace). */
export type ViewerAction = "inspector" | "map" | "3d";

export function viewerShortcut(key: string, options: { typing: boolean; modifier: boolean; georeferenced: boolean }): ViewerAction | null {
  if (options.typing || options.modifier) return null;
  if (key === "i" || key === "I") return "inspector";
  if ((key === "m" || key === "M") && options.georeferenced) return "map";
  return null;
}
