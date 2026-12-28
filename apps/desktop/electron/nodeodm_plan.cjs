"use strict";

const DEFAULT_CONTAINER_NAME = "poseye-nodeodm";
const DEFAULT_CPU_IMAGE = "opendronemap/nodeodm:3.6.2";
const DEFAULT_GPU_IMAGE = "opendronemap/nodeodm:3.6.2-gpu";
// Tags can be moved on Docker Hub; a digest always names the build that was tested.
const IMAGE_DIGESTS = {
  [DEFAULT_CPU_IMAGE]: "sha256:fcd99eb23d8db194a7d1dc95f029f518283b3d6be32dd64422395f4e7af56720",
  [DEFAULT_GPU_IMAGE]: "sha256:4013b4977c267afa8d7bb3ba99a2fcdf55f710ec32f26061800c989f48f3a3c9",
};
const MANAGED_LABEL_KEY = "org.posEye.managed";
const MANAGED_LABEL_VALUE = "true";

function isPosEyeManaged(
  container,
  { cpuImage = DEFAULT_CPU_IMAGE, gpuImage = DEFAULT_GPU_IMAGE, containerName = DEFAULT_CONTAINER_NAME } = {},
) {
  if (!container || typeof container !== "object") return false;
  if (container.labels && container.labels[MANAGED_LABEL_KEY] === MANAGED_LABEL_VALUE) {
    return true;
  }
  const normalizedName = typeof container.name === "string" ? container.name.replace(/^\/+/, "") : "";
  const img = container.image || container.configImage || "";
  return normalizedName === containerName && (img === cpuImage || img === gpuImage);
}

function buildDockerRunArgs({
  containerName = DEFAULT_CONTAINER_NAME,
  image = DEFAULT_CPU_IMAGE,
  gpu = false,
  hasNvidiaRuntime = false,
  port = 3000,
} = {}) {
  const args = [
    "run",
    "-d",
    "--name", containerName,
    "--label", `${MANAGED_LABEL_KEY}=${MANAGED_LABEL_VALUE}`,
    "--restart", "unless-stopped",
    // NodeODM has no authentication, so it must never be reachable from the network.
    "-p", `127.0.0.1:${port}:3000`,
  ];
  if (gpu) {
    args.push(
      "--gpus", "all",
      "-e", "NVIDIA_VISIBLE_DEVICES=all",
      "-e", "NVIDIA_DRIVER_CAPABILITIES=compute,utility",
    );
    if (hasNvidiaRuntime) {
      args.push("--runtime", "nvidia");
    }
  }
  args.push(image);
  return args;
}

function isGpuLaunchError(err) {
  const msg = String(err && err.message ? err.message : err);
  return /gpu|nvidia|runtime|could not select device|device driver/i.test(msg);
}

/**
 * RepoDigests entries look like "opendronemap/nodeodm@sha256:...". True only when one of them
 * names the pinned digest for this image. An image without a registry digest (built locally,
 * or loaded from a tar) does not match, and neither does one whose tag was moved to other content.
 */
function repoDigestsMatch(repoDigests, image) {
  const digest = IMAGE_DIGESTS[image];
  if (!digest || !Array.isArray(repoDigests)) return false;
  const repo = image.slice(0, image.lastIndexOf(":"));
  return repoDigests.some((d) => typeof d === "string" && (d === `${repo}@${digest}` || d.endsWith(`/${repo}@${digest}`)));
}

function containerMatchesTarget(container, { targetImage, gpu }) {
  if (!container || container.status !== "running") return false;
  const img = container.image || container.configImage || "";
  if (img !== targetImage || container.publicPort) return false;
  // Production inspection always sets repoDigests; when a caller did not inspect digests, the check is skipped.
  if (container.repoDigests !== undefined && !repoDigestsMatch(container.repoDigests, targetImage)) return false;
  return gpu ? Boolean(container.hasGpu) : !container.hasGpu;
}

/** True when the image is present and its registry digest is the pinned one (or, for ops without digests, present). */
async function imageReady(ops, image) {
  if (typeof ops.imageVerified === "function") return ops.imageVerified(image);
  return ops.imageLocal(image);
}

async function ensureImageAvailable(ops, image) {
  if (await imageReady(ops, image)) return;
  // A local tag that does not carry the pinned digest is treated as absent: the pull below replaces it.
  if (ops.loadOfflineTar) {
    const loaded = await ops.loadOfflineTar(image);
    if (loaded && (await ops.imageLocal(image))) return;
  }
  await ops.pullImage(image);
  if (typeof ops.imageVerified === "function" && !(await ops.imageVerified(image))) {
    throw Object.assign(new Error(`Downloaded ${image} does not match the pinned digest ${IMAGE_DIGESTS[image] || "(none)"}`), { phase: "nodeodm_error" });
  }
}

async function planNodeOdm(ops, opts = {}) {
  const {
    gpuPreferred = true,
    cpuImage = DEFAULT_CPU_IMAGE,
    gpuImage = DEFAULT_GPU_IMAGE,
    containerName = DEFAULT_CONTAINER_NAME,
    port = 3000,
  } = opts;

  const log = typeof ops.log === "function" ? ops.log : () => {};

  const existing = await ops.inspectContainer(containerName);
  if (existing && !isPosEyeManaged(existing, { cpuImage, gpuImage, containerName })) {
    const existingImg = existing.image || existing.configImage || "unknown";
    throw Object.assign(new Error(
      `Container '${containerName}' exists and is not managed by posEye (image: '${existingImg}'). ` +
      `Refusing to remove an unmanaged container. Please stop or remove '${containerName}' manually, then select Retry setup.`,
    ), { phase: "nodeodm_error" });
  }

  const gpuUsable = Boolean(gpuPreferred && (await ops.hostGpuUsable()));
  let targetImage = gpuUsable ? gpuImage : cpuImage;
  let useGpu = gpuUsable;
  let fallbackReason = null;

  if (containerMatchesTarget(existing, { targetImage, gpu: useGpu })) {
    log("info", `Reusing running ${useGpu ? "GPU" : "CPU"} NodeODM container (${targetImage})`);
    return { action: "reused", image: targetImage, gpu: useGpu, reason: null };
  }

  if (useGpu) {
    try {
      await ensureImageAvailable(ops, gpuImage);
    } catch (pullErr) {
      if (pullErr?.phase === "setup_cancelled") throw pullErr;
      fallbackReason = `Failed to pull GPU image ${gpuImage}: ${pullErr && pullErr.message ? pullErr.message : pullErr}`;
      log("warn", `${fallbackReason}; falling back to CPU image ${cpuImage}`);
      useGpu = false;
      targetImage = cpuImage;

      if (containerMatchesTarget(existing, { targetImage: cpuImage, gpu: false })) {
        return { action: "fallback_cpu", image: cpuImage, gpu: false, reason: fallbackReason };
      }
    }
  }

  if (!useGpu) {
    await ensureImageAvailable(ops, cpuImage);
  }

  const wasUpgrade = Boolean(existing && existing.status === "running");
  if (existing) {
    const existingImg = existing.image || existing.configImage || "unknown";
    log("info", `Removing existing managed NodeODM container '${containerName}' (${existingImg}, status: ${existing.status || "unknown"})`);
    await ops.removeContainer(containerName);
  }

  const launchContainer = async (image, gpu) => {
    const hasNvidiaRuntime = gpu && ops.hasNvidiaRuntime ? Boolean(await ops.hasNvidiaRuntime()) : false;
    const args = buildDockerRunArgs({ containerName, image, gpu, hasNvidiaRuntime, port });
    await ops.createContainer({ containerName, image, gpu, args });
  };

  try {
    await launchContainer(targetImage, useGpu);
    if (fallbackReason) {
      return { action: "fallback_cpu", image: targetImage, gpu: false, reason: fallbackReason };
    }
    return {
      action: wasUpgrade ? "upgraded" : "created",
      image: targetImage,
      gpu: useGpu,
      reason: null,
    };
  } catch (err) {
    if (useGpu && isGpuLaunchError(err)) {
      const startFallbackReason = `GPU container launch failed (${err && err.message ? err.message : err}); falling back to CPU image ${cpuImage}`;
      log("warn", startFallbackReason);
      await ops.removeContainer(containerName).catch(() => {});
      await ensureImageAvailable(ops, cpuImage);
      await launchContainer(cpuImage, false);
      return { action: "fallback_cpu", image: cpuImage, gpu: false, reason: startFallbackReason };
    }
    throw err;
  }
}

/** Start or reuse the engine and wait until it answers; a reused container that stays silent is recreated once. */
async function provisionNodeOdm(ops, opts = {}) {
  const plan = await planNodeOdm(ops, opts);
  try {
    await ops.waitReady(plan);
    return plan;
  } catch (err) {
    if (plan.action !== "reused" || err?.phase === "setup_cancelled") throw err;
    if (ops.log) ops.log("warn", `Running NodeODM container did not respond (${err.message}); recreating it`);
  }
  await ops.removeContainer(opts.containerName || DEFAULT_CONTAINER_NAME);
  const fresh = await planNodeOdm(ops, opts);
  await ops.waitReady(fresh);
  return fresh;
}

module.exports = {
  DEFAULT_CONTAINER_NAME,
  DEFAULT_CPU_IMAGE,
  DEFAULT_GPU_IMAGE,
  IMAGE_DIGESTS,
  MANAGED_LABEL_KEY,
  repoDigestsMatch,
  MANAGED_LABEL_VALUE,
  isPosEyeManaged,
  buildDockerRunArgs,
  isGpuLaunchError,
  planNodeOdm,
  provisionNodeOdm,
};
