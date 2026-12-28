"use strict";

const path = require("node:path");

/**
 * True when target is strictly inside root. A sibling that shares a prefix (dist2 next to dist)
 * is outside, because path.relative() yields "../dist2/...".
 */
function isInside(root, target) {
  const rel = path.relative(root, target);
  return rel !== "" && !rel.startsWith("..") && !path.isAbsolute(rel);
}

module.exports = { isInside };
