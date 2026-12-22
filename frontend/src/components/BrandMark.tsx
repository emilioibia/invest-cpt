import React from "react";

interface BrandMarkProps {
  size?: number;
  variant?: "light" | "dark";
  layout?: "horizontal" | "stacked";
  subtitle?: string;
}

export function BrandMark({
  size = 34,
  variant = "dark",
  layout = "horizontal",
  subtitle,
}: BrandMarkProps) {
  const isDark = variant === "dark";
  const badgeSrc = "/logo-bclean-badge.png";

  if (layout === "stacked") {
    const iconDim = Math.max(54, Math.round(size * 0.68));
    return (
      <span className={`brand-mark brand-mark--stacked ${isDark ? "brand-mark--dark" : ""}`}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={badgeSrc}
          alt="Bclean Invest"
          width={iconDim}
          height={iconDim}
          className="brand-mark__badge"
        />
        <span className="brand-mark__wordmark brand-mark__wordmark--stacked">
          <span className="brand-mark__title brand-mark__title--stacked">Bclean</span>
          <span className="brand-mark__tagline brand-mark__tagline--stacked">INVEST</span>
        </span>
        {subtitle ? <span className="brand-mark__sub">{subtitle}</span> : null}
      </span>
    );
  }

  // Horizontal lockup: GitHub-inspired white circular badge with dark fox-B silhouette + Bclean
  const iconDim = Math.max(26, size);

  return (
    <span className={`brand-mark ${isDark ? "brand-mark--dark" : ""}`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={badgeSrc}
        alt="Bclean Invest"
        width={iconDim}
        height={iconDim}
        className="brand-mark__badge"
      />
      <span className="brand-mark__wordmark">
        <span className="brand-mark__title">Bclean</span>
        <span className="brand-mark__tagline">INVEST</span>
      </span>
      {subtitle ? (
        <span className="brand-mark__divider">
          <span className="brand-mark__sub">{subtitle}</span>
        </span>
      ) : null}
    </span>
  );
}
