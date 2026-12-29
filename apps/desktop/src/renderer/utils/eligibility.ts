/** Measurement status from the quality report (`measurementEligibility`). Words come from the report's own rules. */

export type MeasureStatus = "relative" | "invalid" | "georeferenced-unverified" | "checkpoint-validated";
export type MeasureKind = "distance" | "area" | "volume";

export type Eligibility = {
  overall: MeasureStatus;
  measurements: Record<MeasureKind, MeasureStatus>;
  reasons: string[];
  /** The height reference the checkpoints use, or a statement that it is unknown. */
  heightReference?: string;
  /** Checkpoints whose 3D error is far above the rest, with their error in metres. */
  checkpointError?: { outliers?: { id: string; error3DM: number }[] } | null;
};

const LABEL: Record<MeasureStatus, string> = {
  relative: "Model units only",
  invalid: "Withheld",
  "georeferenced-unverified": "Placed on Earth, not checked",
  "checkpoint-validated": "Checked for this project",
};

const KIND_LABEL: Record<MeasureKind, string> = { distance: "Distance", area: "Area", volume: "Volume" };

/** Why a number is withheld, in the report's own words. Used wherever a withheld number would otherwise be blank or an error. */
export function withheldReason(eligibility: Eligibility | null | undefined, kind: MeasureKind): string {
  const reasons = (eligibility?.reasons ?? []).filter(Boolean);
  return reasons.length ? reasons.join(" ") : `This project's ${KIND_LABEL[kind].toLowerCase()} numbers are not reliable enough to show or export. The quality report says why.`;
}

export function statusLabel(status: MeasureStatus): string {
  return LABEL[status] ?? "Status unknown";
}

/** One row per measurement kind, in the order the inspector shows them. */
export function eligibilityRows(eligibility: Eligibility): { kind: MeasureKind; label: string; status: string; tone: "ok" | "warn" | "danger" | "" }[] {
  return (["distance", "area", "volume"] as const).map((kind) => {
    const status = eligibility.measurements?.[kind];
    const tone = status === "checkpoint-validated" ? "ok" : status === "invalid" ? "danger" : status === "georeferenced-unverified" ? "warn" : "";
    return { kind, label: KIND_LABEL[kind], status: status ? statusLabel(status) : "Status unknown", tone };
  });
}
