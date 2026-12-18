import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { apiBaseSync, downloadAsset, formatDuration } from "../api";
import BrandLogo from "../components/BrandLogo";
import { toast } from "../components/Toast";
import Button from "../components/Button";
import MeasurementTools from "../components/MeasurementTools";
import ThreeViewer, { type MeasureResult, type ModelStats, type ModelLoadPhase, type ThreeViewerHandle } from "../components/ThreeViewer";
import { useProject } from "../hooks/useProject";

export default function Viewer() {
  const { id } = useParams();
  const nav = useNavigate();
  const { job, refresh } = useProject(id);
  const [tool, setTool] = useState<"orbit" | "distance" | "screenshot">("orbit");
  const [layers, setLayers] = useState({ mesh: true, ortho: false, cloud: false, dem: false });
  const [wireframe, setWireframe] = useState(false);
  const [coords, setCoords] = useState("—");
  const [measure, setMeasure] = useState<MeasureResult>(null);
  const [stats, setStats] = useState<ModelStats | null>(null);
  const [loadProgress, setLoadProgress] = useState<number | null>(null);
  const [activeTab, setActiveTab] = useState<"mesh" | "pointcloud" | "orthomap">("mesh");
  const [modelPhase, setModelPhase] = useState<ModelLoadPhase>("idle");

  const [modelStatus, setModelStatus] = useState<"idle" | "loading" | "ready" | "error" | "no_model">("idle");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [sidebarWidth, setSidebarWidth] = useState(300);
  const [isCollapsed, setIsCollapsed] = useState(false);
  const isDraggingRef = useRef(false);

  const viewerRef = useRef<ThreeViewerHandle>(null);

  const assetUrl = useCallback(
    (asset: string) => `${apiBaseSync()}/jobs/${id}/assets/${asset}`,
    [id]
  );

  const modelUrl = useMemo(() => {
    if (!id || !job?.hasModel) return null;
    return assetUrl("model.glb");
  }, [id, job?.hasModel, assetUrl]);

  useEffect(() => {
    if (job && !job.hasModel) {
      setModelStatus("no_model");
    }
  }, [job]);

  const onCoords = useCallback((t: string) => setCoords(t), []);
  const onMeasure = useCallback((r: MeasureResult) => setMeasure(r), []);

  const resetCamera = () => viewerRef.current?.resetCamera();
  const clearMeasurements = () => {
    viewerRef.current?.clearMeasurements();
    setMeasure(null);
  };

  function screenshot() {
    // Try ThreeViewer's direct canvas capture first (preserveDrawingBuffer=true)
    const dataUrl = viewerRef.current?.takeScreenshot?.();
    if (dataUrl) {
      const a = document.createElement("a");
      a.href = dataUrl;
      a.download = `${job?.name || "model"}-view.png`;
      a.click();
      return;
    }
    // Fallback: grab canvas from DOM
    const canvas = document.querySelector("canvas");
    if (!(canvas instanceof HTMLCanvasElement)) return;
    const a = document.createElement("a");
    a.href = canvas.toDataURL("image/png");
    a.download = `${job?.name || "model"}-view.png`;
    a.click();
  }

  const onMouseDownResizer = (e: React.MouseEvent) => {
    e.preventDefault();
    isDraggingRef.current = true;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";

    const onMouseMove = (moveEvent: MouseEvent) => {
      if (!isDraggingRef.current) return;
      const newWidth = Math.max(220, Math.min(550, moveEvent.clientX));
      setSidebarWidth(newWidth);
    };

    const onMouseUp = () => {
      isDraggingRef.current = false;
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onMouseUp);
    };

    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onMouseUp);
  };

  const handleExport = (asset: string, defaultFilename: string) => {
    if (!id) return;
    void downloadAsset(id, asset, defaultFilename).then((ok) => {
      toast(ok ? `Saved ${defaultFilename}` : "Export canceled", ok ? "ok" : "err");
    }).catch((err) => toast(err instanceof Error ? err.message : "Export failed", "err"));
  };

  const isGeoreferenced = Boolean(job?.isGeoreferenced);
  const hasGpsTelemetry = Boolean(job && job.geotagged > 0);

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100vh", overflow: "hidden" }}>
      {/* Top Toolbar */}
      <div className="toolbar">
        <BrandLogo size={22} showWordmark={true} style={{ marginRight: 8 }} />
        <div className="toolbar-sep" />
        <Button onClick={() => nav("/projects")}>Projects</Button>
        <div className="toolbar-sep" />
        <Button
          variant="ghost"
          style={{ padding: "4px 8px", fontSize: 12 }}
          onClick={() => setIsCollapsed(!isCollapsed)}
          title={isCollapsed ? "Expand Sidebar" : "Collapse Sidebar"}
        >
          {isCollapsed ? "Show Panel" : "Hide Panel"}
        </Button>
        <div className="toolbar-sep" />
        <strong style={{ fontSize: 13, color: "var(--text-primary)" }}>{job?.name || id}</strong>
        <div style={{ flex: 1 }} />

        {/* WebODM-style multi-viewer tabs */}
        <div style={{ display: "flex", background: "var(--bg-panel-header)", padding: 2, borderRadius: 6, gap: 2, marginRight: 12 }}>
          <button
            type="button"
            className={`btn ${activeTab === "mesh" ? "btn-primary" : "btn-ghost"}`}
            style={{ fontSize: 11, padding: "3px 10px", height: 26 }}
            onClick={() => setActiveTab("mesh")}
          >
            3D Mesh
          </button>
          <button
            type="button"
            className={`btn ${activeTab === "pointcloud" ? "btn-primary" : "btn-ghost"}`}
            style={{ fontSize: 11, padding: "3px 10px", height: 26 }}
            onClick={() => setActiveTab("pointcloud")}
          >
            Point Cloud — Export
          </button>
          <button
            type="button"
            className={`btn ${activeTab === "orthomap" ? "btn-primary" : "btn-ghost"}`}
            style={{ fontSize: 11, padding: "3px 10px", height: 26 }}
            onClick={() => setActiveTab("orthomap")}
          >
            Orthophoto — Export
          </button>
        </div>

        {/* Viewer tool controls */}
        {activeTab === "mesh" && (
          <>
            <Button
              variant={wireframe ? "primary" : "ghost"}
              style={{ padding: "4px 8px", fontSize: 12 }}
              onClick={() => setWireframe(!wireframe)}
              title="Toggle wireframe (W)"
            >
              Wireframe
            </Button>
            <div className="toolbar-sep" />
            <Button onClick={resetCamera} title="Reset camera (R)">Reset View (R)</Button>
          </>
        )}

        {id && job?.hasModel && (
          <>
            <Button variant="secondary" onClick={() => handleExport("model.glb", `${job?.name || "model"}.glb`)}>
              Export GLB
            </Button>
            {job.assets?.laz && (
              <Button variant="secondary" onClick={() => handleExport("model.laz", `${job?.name || "model"}.laz`)}>
                LAZ
              </Button>
            )}
            {job.assets?.orthophoto && (
              <Button variant="secondary" onClick={() => handleExport("orthophoto.tif", `${job?.name || "model"}_orthophoto.tif`)}>
                GeoTIFF
              </Button>
            )}
            {job.assets?.dsm && (
              <Button variant="secondary" onClick={() => handleExport("dsm.tif", `${job?.name || "model"}_dsm.tif`)}>
                DSM
              </Button>
            )}
            {job.assets?.dtm && (
              <Button variant="secondary" onClick={() => handleExport("dtm.tif", `${job?.name || "model"}_dtm.tif`)}>
                DTM
              </Button>
            )}
            {job.assets?.report && (
              <Button variant="secondary" onClick={() => handleExport("report.pdf", `${job?.name || "model"}_report.pdf`)}>
                Report
              </Button>
            )}
          </>
        )}
        <Button onClick={screenshot} title="Save screenshot">Screenshot</Button>
      </div>

      {/* Main 3D Viewport Layout */}
      <div className="viewer-layout">
        {/* Left Resizable Sidebar */}
        {!isCollapsed && (
          <>
            <div
              className="viewer-sidebar"
              style={{ width: sidebarWidth, padding: 16 }}
            >
              <MeasurementTools
                tool={tool}
                onTool={(t) => {
                  if (t === "screenshot") screenshot();
                  else setTool(t);
                }}
                onClearMeasure={clearMeasurements}
                hasActiveMeasure={Boolean(measure)}
                layers={layers}
                onLayer={(k, v) => setLayers((prev) => ({ ...prev, [k]: v }))}
                coords={coords}
                modelStatus={modelStatus}
                info={{
                  verts: stats ? stats.vertices.toLocaleString() : modelStatus === "loading" ? "Loading…" : "—",
                  faces: stats ? stats.triangles.toLocaleString() : modelStatus === "loading" ? "Loading…" : "—",
                  georef: isGeoreferenced && job?.georeferencing?.metricScaleStatus === "gcp_control"
                    ? `Metric (GCP control) · ${job.accuracy?.controlPoints?.count ?? "?"} control pts, no checkpoints`
                    : isGeoreferenced
                    ? `Metric (Consumer GNSS) · ${job?.geotagged ?? 0} geotags`
                    : hasGpsTelemetry
                    ? `Relative · ${job?.geotagged ?? 0} GPS frames`
                    : "Dimensionless / Relative",
                }}
                assets={job?.assets}
              />

              {/* Bounding box dimensions */}
              {stats?.bbox && (
                <div
                  style={{
                    marginTop: 12,
                    padding: "10px 12px",
                    background: "var(--bg-panel-header)",
                    border: "1px solid var(--border-light)",
                    borderRadius: "var(--radius)",
                    fontSize: 11,
                  }}
                >
                  <div style={{ fontWeight: 600, color: "var(--text-secondary)", marginBottom: 6, fontSize: 10, textTransform: "uppercase", letterSpacing: "0.06em" }}>
                    Bounding Box
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "2px 8px", fontFamily: "var(--font-mono)", fontSize: 11 }}>
                    <span style={{ color: "var(--text-muted)" }}>W:</span>
                    <span>{stats.bbox.size.x.toFixed(2)} {isGeoreferenced ? "m" : "u"}</span>
                    <span style={{ color: "var(--text-muted)" }}>D:</span>
                    <span>{stats.bbox.size.z.toFixed(2)} {isGeoreferenced ? "m" : "u"}</span>
                    <span style={{ color: "var(--text-muted)" }}>H:</span>
                    <span>{stats.bbox.size.y.toFixed(2)} {isGeoreferenced ? "m" : "u"}</span>
                  </div>
                </div>
              )}

              {/* Keyboard shortcuts hint */}
              <div
                style={{
                  marginTop: 12,
                  padding: "8px 12px",
                  background: "var(--bg-panel-header)",
                  border: "1px solid var(--border-light)",
                  borderRadius: "var(--radius)",
                  fontSize: 10,
                  color: "var(--text-muted)",
                  lineHeight: 1.6,
                }}
              >
                <div style={{ fontWeight: 600, marginBottom: 4, textTransform: "uppercase", letterSpacing: "0.06em" }}>Shortcuts</div>
                <div><kbd style={{ background: "var(--bg-tertiary)", padding: "0 3px", borderRadius: 2, fontSize: 10 }}>R</kbd> Reset camera</div>
                <div><kbd style={{ background: "var(--bg-tertiary)", padding: "0 3px", borderRadius: 2, fontSize: 10 }}>Esc</kbd> Clear measurement</div>
                <div><kbd style={{ background: "var(--bg-tertiary)", padding: "0 3px", borderRadius: 2, fontSize: 10 }}>Scroll</kbd> Zoom</div>
                <div><kbd style={{ background: "var(--bg-tertiary)", padding: "0 3px", borderRadius: 2, fontSize: 10 }}>Right-drag</kbd> Pan</div>
              </div>

              {/* Processing Duration */}
              {job?.durationSeconds !== undefined && job.durationSeconds > 0 && (
                <div
                  style={{
                    marginTop: 12,
                    padding: "10px 12px",
                    background: "var(--bg-panel-header)",
                    border: "1px solid var(--border-light)",
                    borderRadius: "var(--radius)",
                    fontSize: 11,
                  }}
                >
                  <div style={{ fontWeight: 600, color: "var(--text-secondary)", marginBottom: 4, fontSize: 10, textTransform: "uppercase", letterSpacing: "0.06em" }}>
                    Processing Duration
                  </div>
                  <div style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "#18bc9c", fontWeight: 600 }}>
                    {formatDuration(job.durationSeconds)}
                  </div>
                </div>
              )}

              {/* Georeference Notice Card */}
              <div
                style={{
                  marginTop: 12,
                  padding: "10px 12px",
                  background: "var(--bg-panel-header)",
                  border: "1px solid var(--border-strong)",
                  borderRadius: "var(--radius)",
                  fontSize: 11,
                  lineHeight: 1.4,
                  color: "var(--text-primary)",
                }}
              >
                {isGeoreferenced && job?.georeferencing?.metricScaleStatus === "gcp_control" ? (
                  <>
                    <strong style={{ color: "var(--text-primary)" }}>[METRIC SCALE] Ground control (GCP)</strong>
                    <div style={{ marginTop: 4, color: "var(--text-secondary)" }}>
                      Aligned to {job.accuracy?.controlPoints?.count ?? "?"} control points from {job.gcp?.crsHeader ?? "the GCP file"}.
                      {" "}Control RMS 3D {job.accuracy?.controlPoints?.rms3D != null ? `${Number(job.accuracy.controlPoints.rms3D).toFixed(3)} m` : "—"}
                      {" "}({job.accuracy?.units ?? "meters"}, {job.accuracy?.residualFrame ?? "local ENU"}).
                    </div>
                    <div style={{ marginTop: 4, color: "var(--text-secondary)" }}>
                      Control residuals only: they show fit to the points used for alignment, not independent accuracy. Checkpoints: not evaluated.
                    </div>
                  </>
                ) : isGeoreferenced ? (
                  <>
                    {job?.gcp?.engineResiduals === "missing" && (
                      <div style={{ marginBottom: 4, color: "var(--text-danger)" }}>
                        A GCP file was submitted, but the engine reported no GCP residuals. Do not assume GCP alignment.
                      </div>
                    )}
                    <strong style={{ color: "var(--text-primary)" }}>[METRIC SCALE] Consumer GNSS</strong>
                    <div style={{ marginTop: 4, color: "var(--text-secondary)" }}>
                      Reconstructed with {job?.geotagged} geotagged frames. Subject to standalone drone GNSS variance (±2–5m horizontal).
                    </div>
                  </>
                ) : hasGpsTelemetry ? (
                  <>
                    <strong style={{ color: "var(--text-primary)" }}>[RELATIVE GEOMETRY] Uncalibrated Scale</strong>
                    <div style={{ marginTop: 4, color: "var(--text-secondary)" }}>
                      {job?.geotagged} frames carry GPS EXIF, but bundle adjustment produced a relative coordinate model.
                    </div>
                  </>
                ) : (
                  <>
                    <strong style={{ color: "var(--text-primary)" }}>[ARBITRARY UNITS] Dimensionless Mesh</strong>
                    <div style={{ marginTop: 4, color: "var(--text-secondary)" }}>
                      No GPS telemetry detected. Measurements are in arbitrary dimensionless units.
                    </div>
                  </>
                )}
              </div>
            </div>

            {/* Draggable Divider Handle */}
            <div
              className="viewer-resizer"
              onMouseDown={onMouseDownResizer}
              title="Drag to resize panel"
            />
          </>
        )}

        {/* 3D Canvas / Specialized Viewer Area */}
        <div className="viewer-canvas-wrap">
          {activeTab === "mesh" ? (
            <>
              <ThreeViewer
                ref={viewerRef}
                modelUrl={modelUrl}
                reloadKey={reloadKey}
                modelTransform={job?.georeferencing?.modelTransform ?? null}
                meshVisible={layers.mesh}
                cloudUrl={layers.cloud && job?.assets?.laz ? assetUrl("cloud.json") : null}
                cloudVisible={layers.cloud}
                measuring={tool === "distance"}
                wireframe={wireframe}
                onLoadPhase={(phase, detail) => {
                  setModelPhase(phase);
                  if (phase === "fetching" && detail?.progress !== undefined) {
                    setLoadProgress(detail.progress);
                  }
                  if (phase === "failed") {
                    setModelStatus("error");
                    setLoadError(detail?.message || "Failed to load 3D GLB model.");
                  } else if (phase === "loaded") {
                    setModelStatus("ready");
                    setLoadError(null);
                  } else if (phase !== "idle") {
                    setModelStatus("loading");
                  }
                }}

                showOrtho={layers.ortho}
                orthoUrl={layers.ortho && job?.assets?.orthophoto ? assetUrl("orthophoto.jpg") : null}
                modelReady={modelStatus === "ready"}
                onCoords={onCoords}
                onMeasure={onMeasure}
                onStats={setStats}
                onLoadStart={() => {
                  setModelStatus("loading");
                  setLoadError(null);
                  setLoadProgress(0);
                }}
                onLoadProgress={(pct) => setLoadProgress(pct)}
                onLoadSuccess={() => {
                  setModelStatus("ready");
                  setLoadError(null);
                  setLoadProgress(null);
                }}
                onLoadError={(err) => {
                  setModelStatus("error");
                  setLoadError(err);
                  setLoadProgress(null);
                }}
              />

              {/* Model Loading Overlay */}
              {modelStatus === "loading" && (
                <div style={{
                  position: "absolute",
                  top: 20,
                  left: 20,
                  background: "rgba(30, 39, 46, 0.92)",
                  border: "1px solid var(--border-light)",
                  padding: "10px 16px",
                  borderRadius: "var(--radius)",
                  color: "#fff",
                  fontSize: 12,
                  display: "flex",
                  alignItems: "center",
                  gap: 10,
                  boxShadow: "var(--shadow-md)",
                  minWidth: 200,
                }}>
                  <span className="status-dot checking" style={{ animation: "pulse 1s infinite" }} />
                  <div style={{ flex: 1 }}>
                    <div style={{ fontWeight: 600 }}>
                      {modelPhase === "fetching"
                        ? `Fetching 3D mesh… ${loadProgress ? `(${loadProgress}%)` : ""}`
                        : modelPhase === "parsing" || modelPhase === "decoding"
                        ? "Decompressing Draco geometry…"
                        : modelPhase === "uploading"
                        ? "Uploading geometry & textures to GPU…"
                        : modelPhase === "framing"
                        ? "Framing camera to model bounds…"
                        : modelPhase === "rendering"
                        ? "Rendering first frame…"
                        : "Initializing 3D viewport…"}
                    </div>
                    {loadProgress !== null && loadProgress > 0 && (
                      <div style={{ marginTop: 6, height: 3, background: "rgba(255,255,255,0.15)", borderRadius: 2 }}>
                        <div style={{ height: "100%", width: `${loadProgress}%`, background: "#18bc9c", borderRadius: 2, transition: "width 0.3s" }} />
                      </div>
                    )}
                  </div>
                  {loadProgress !== null && loadProgress > 0 && (
                    <span style={{ fontFamily: "var(--font-mono)", fontSize: 11 }}>{loadProgress}%</span>
                  )}
                </div>
              )}

              {/* Error Overlay */}
              {modelStatus === "error" && (
                <div style={{
                  position: "absolute",
                  top: 20,
                  left: 20,
                  background: "rgba(192, 57, 43, 0.95)",
                  border: "1px solid #c0392b",
                  padding: "10px 16px",
                  borderRadius: "var(--radius)",
                  color: "#fff",
                  fontSize: 12,
                  boxShadow: "var(--shadow-md)",
                  display: "flex",
                  alignItems: "center",
                  gap: 12,
                }}>
                  <span>{loadError || "Could not load 3D model."}</span>
                  <Button
                    variant="secondary"
                    style={{ fontSize: 11, padding: "2px 8px" }}
                    onClick={() => {
                      setReloadKey((k) => k + 1);
                      void refresh();
                    }}
                  >
                    Retry
                  </Button>
                </div>
              )}

              {modelStatus === "no_model" && (
                <div style={{
                  position: "absolute",
                  top: "40%",
                  left: "50%",
                  transform: "translate(-50%, -50%)",
                  background: "rgba(30, 39, 46, 0.92)",
                  border: "1px solid var(--border-light)",
                  padding: "20px 28px",
                  borderRadius: "var(--radius)",
                  color: "#fff",
                  textAlign: "center",
                  boxShadow: "var(--shadow-md)",
                }}>
                  <div style={{ marginBottom: 10, display: "flex", justifyContent: "center" }}>
                    <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#18bc9c" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="M12 2l9 5v10l-9 5-9-5V7l9-5z" />
                      <path d="M12 22V12" />
                      <path d="M21 7l-9 5-9-5" />
                    </svg>
                  </div>
                  <h3 style={{ margin: "0 0 6px 0" }}>No 3D Model Generated</h3>
                  <p style={{ color: "var(--text-muted)", fontSize: 12, maxWidth: 320, margin: "0 0 16px 0" }}>
                    This project has not completed photogrammetry reconstruction or the GLB asset was not created.
                  </p>
                  <Button variant="primary" onClick={() => nav(`/processing/${id}`)}>
                    Check Pipeline Progress
                  </Button>
                </div>
              )}

              {/* Coordinate HUD */}
              <div
                style={{
                  position: "absolute",
                  bottom: 10,
                  left: 10,
                  background: "rgba(0, 0, 0, 0.75)",
                  color: "#fff",
                  padding: "4px 10px",
                  borderRadius: 4,
                  fontSize: 11,
                  fontFamily: "var(--font-mono)",
                  pointerEvents: "none",
                }}
              >
                {coords}
              </div>

              {/* Measurement HUD */}
              {measure && (
                <div
                  style={{
                    position: "absolute",
                    top: 12,
                    left: "50%",
                    transform: "translateX(-50%)",
                    background: "rgba(24, 188, 156, 0.95)",
                    color: "#1e272e",
                    padding: "8px 18px",
                    borderRadius: 6,
                    fontSize: 13,
                    fontWeight: 700,
                    display: "flex",
                    alignItems: "center",
                    gap: 12,
                    boxShadow: "0 4px 12px rgba(0, 0, 0, 0.35)",
                  }}
                >
                  <span>
                    Total: {measure.distance.toFixed(2)} {isGeoreferenced ? "m (approx.)" : "model units"}
                  </span>
                  <button
                    type="button"
                    onClick={clearMeasurements}
                    style={{
                      background: "rgba(0, 0, 0, 0.15)",
                      border: "none",
                      borderRadius: 4,
                      padding: "2px 6px",
                      cursor: "pointer",
                      fontSize: 11,
                      fontWeight: 600,
                    }}
                    title="Clear measurements (Esc)"
                  >
                    Clear
                  </button>
                </div>
              )}

              {/* Wireframe badge */}
              {wireframe && (
                <div
                  style={{
                    position: "absolute",
                    bottom: 10,
                    right: 10,
                    background: "rgba(240, 246, 252, 0.15)",
                    border: "1px solid rgba(240, 246, 252, 0.3)",
                    color: "#fff",
                    padding: "3px 8px",
                    borderRadius: 3,
                    fontSize: 10,
                    fontFamily: "var(--font-mono)",
                    pointerEvents: "none",
                  }}
                >
                  WIREFRAME
                </div>
              )}
            </>
          ) : activeTab === "pointcloud" ? (
            <div style={{ padding: 32, maxWidth: 840, margin: "0 auto", overflowY: "auto", height: "100%", color: "var(--text-primary)" }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 20 }}>
                <div>
                  <h2 style={{ margin: "0 0 4px 0", fontSize: 20 }}>Point Cloud (LAZ / LAS)</h2>
                  <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                    Dense point cloud data generated from aerial photogrammetry bundle adjustment
                  </div>
                </div>
                {job?.assets?.laz && id && (
                  <Button variant="primary" onClick={() => handleExport("model.laz", `${job?.name || "model"}.laz`)}>
                    Download LAZ Point Cloud
                  </Button>
                )}
              </div>

              <div style={{ background: "var(--bg-panel)", border: "1px solid var(--border-strong)", borderRadius: "var(--radius)", padding: 20, marginBottom: 20 }}>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 12, color: "var(--text-secondary)", textTransform: "uppercase", marginBottom: 6 }}>Asset Status</div>
                    <div>{job?.assets?.laz ? "LAZ Point Cloud Generated" : "Processing / Unavailable"}</div>
                  </div>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 12, color: "var(--text-secondary)", textTransform: "uppercase", marginBottom: 6 }}>Coordinate System</div>
                    <div>{isGeoreferenced ? "Georeferenced (Projected UTM / WGS84)" : "Arbitrary / Relative"}</div>
                  </div>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 12, color: "var(--text-secondary)", textTransform: "uppercase", marginBottom: 6 }}>Geotagged Aerial Frames</div>
                    <div>{job?.geotagged ?? 0} frames with GNSS EXIF</div>
                  </div>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 12, color: "var(--text-secondary)", textTransform: "uppercase", marginBottom: 6 }}>Standard Formats</div>
                    <div>ASPRS LAS / Compressed LAZ 1.4</div>
                  </div>
                </div>
              </div>

              <div style={{ background: "rgba(234, 179, 8, 0.1)", border: "1px solid rgba(234, 179, 8, 0.3)", borderRadius: "var(--radius)", padding: 12, marginBottom: 16, fontSize: 12, color: "#eab308" }}>
                <strong>Viewer Status:</strong> Full-resolution LAZ streaming is unavailable in this tab. Enable Point preview in the 3D Mesh sidebar or download the LAZ file for Potree, CloudCompare, or QGIS.
              </div>

              <div style={{ background: "var(--bg-panel-header)", border: "1px solid var(--border-light)", borderRadius: "var(--radius)", padding: 16, fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.6 }}>
                <strong>Data Preservation:</strong> Dense point clouds are exported in standard ASPRS LAS/LAZ format with 3D coordinate metadata. Mesh visualization remains available in the 3D Mesh tab.
              </div>
            </div>
          ) : (
            <div style={{ padding: 32, maxWidth: 840, margin: "0 auto", overflowY: "auto", height: "100%", color: "var(--text-primary)" }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 20 }}>
                <div>
                  <h2 style={{ margin: "0 0 4px 0", fontSize: 20 }}>Orthophoto & Elevation Rasters</h2>
                  <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                    True-scale georeferenced orthomosaic and digital surface elevation models
                  </div>
                </div>
                {job?.assets?.orthophoto && id && (
                  <Button variant="primary" onClick={() => handleExport("orthophoto.tif", `${job?.name || "model"}_orthophoto.tif`)}>
                    Download GeoTIFF Orthophoto
                  </Button>
                )}
              </div>

              <div style={{ background: "var(--bg-panel)", border: "1px solid var(--border-strong)", borderRadius: "var(--radius)", padding: 20, marginBottom: 20 }}>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, marginBottom: 16 }}>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 12, color: "var(--text-secondary)", textTransform: "uppercase", marginBottom: 6 }}>Orthophoto GeoTIFF</div>
                    <div>{job?.assets?.orthophoto ? "Ready for GIS import (QGIS, ArcGIS)" : "Unavailable"}</div>
                  </div>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 12, color: "var(--text-secondary)", textTransform: "uppercase", marginBottom: 6 }}>Elevation Products</div>
                    <div>{job?.assets?.dsm ? "DSM Available" : "DSM N/A"} · {job?.assets?.dtm ? "DTM Available" : "DTM N/A"}</div>
                  </div>
                </div>

                <div style={{ display: "flex", gap: 10 }}>
                  {job?.assets?.dsm && id && (
                    <Button variant="secondary" onClick={() => handleExport("dsm.tif", `${job?.name || "model"}_dsm.tif`)}>
                      Export DSM (.tif)
                    </Button>
                  )}
                  {job?.assets?.dtm && id && (
                    <Button variant="secondary" onClick={() => handleExport("dtm.tif", `${job?.name || "model"}_dtm.tif`)}>
                      Export DTM (.tif)
                    </Button>
                  )}
                  {job?.assets?.report && id && (
                    <Button variant="secondary" onClick={() => handleExport("report.pdf", `${job?.name || "model"}_report.pdf`)}>
                      Quality Report (PDF)
                    </Button>
                  )}
                </div>
              </div>

              <div style={{ background: "rgba(234, 179, 8, 0.1)", border: "1px solid rgba(234, 179, 8, 0.3)", borderRadius: "var(--radius)", padding: 12, marginBottom: 16, fontSize: 12, color: "#eab308" }}>
                <strong>Viewer Status:</strong> Interactive 2D map/orthophoto rendering is unavailable in this version. Download the GeoTIFF raster below for use in GIS applications (QGIS, ArcGIS).
              </div>

              <div style={{ background: "var(--bg-panel-header)", border: "1px solid var(--border-light)", borderRadius: "var(--radius)", padding: 16, fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.6 }}>
                <strong>Geospatial Products:</strong> 2D Orthophoto and Digital Surface Model (DSM/DTM) GeoTIFFs preserve embedded spatial referencing (CRS/datum and pixel ground sample distance).
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
