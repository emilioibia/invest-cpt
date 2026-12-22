import React from "react";

interface BrandMarkProps {
  size?: number;
  variant?: "light" | "dark";
  layout?: "horizontal" | "stacked";
  subtitle?: string;
}

export function BrandMark({
  size = 34,
  variant = "light",
  layout = "horizontal",
  subtitle,
}: BrandMarkProps) {
  const isDark = variant === "dark";

  if (layout === "stacked") {
    const src = isDark ? "/logo-clean-b-full-dark.png" : "/logo-clean-b-full.png";
    const height = Math.max(64, size);
    const width = Math.round(height * 0.9);
    return (
      <span className={`brand-mark brand-mark--stacked ${isDark ? "brand-mark--dark" : ""}`}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={src}
          alt="Clean B Investments"
          width={width}
          height={height}
          className="brand-mark__full"
        />
        {subtitle ? <span className="brand-mark__sub">{subtitle}</span> : null}
      </span>
    );
  }

  // Horizontal lockup: crisp geometric fox icon + CLEAN B / INVESTMENTS
  const iconHeight = Math.max(24, size);
  const iconWidth = Math.round(iconHeight * (614 / 466));
  const iconSrc = isDark ? "/logo-clean-b-icon-dark.png" : "/logo-clean-b-icon.png";

  return (
    <span className={`brand-mark ${isDark ? "brand-mark--dark" : ""}`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={iconSrc}
        alt="Clean B"
        width={iconWidth}
        height={iconHeight}
        className="brand-mark__logo"
      />
      <span className="brand-mark__wordmark">
        <span className="brand-mark__title">CLEAN B</span>
        <span className="brand-mark__tagline">INVESTMENTS</span>
      </span>
      {subtitle ? (
        <span className="brand-mark__divider">
          <span className="brand-mark__sub">{subtitle}</span>
        </span>
      ) : null}
    </span>
  );
}
